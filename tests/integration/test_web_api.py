"""The parts of the API the web app uses: runs, tracker stages, resume files, settings."""

import shutil
import time
from collections.abc import Iterator
from pathlib import Path
from threading import Event
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from applypilot.api.main import create_app
from applypilot.api.openapi import describe
from applypilot.config import LLMSettings, Settings, load_experiment
from applypilot.errors import LLMUnavailableError
from applypilot.observability.tracing import Tracer
from applypilot.runs import NewRun
from applypilot.runs.queue import RESTARTED, UNEXPECTED
from tests.conftest import FIXTURES, ROOT

TEXT = (FIXTURES / "postings" / "posting.txt").read_text(encoding="utf-8")


@pytest.fixture
def own(settings: Settings, tmp_path: Path) -> Settings:
    """Settings whose data folder may be written to: pasted postings and resumes land there."""
    shutil.copytree(FIXTURES / "profile", tmp_path / "data" / "profile")
    return settings.model_copy(
        update={"data_dir": tmp_path / "data", "profile_dir": tmp_path / "data" / "profile"}
    )


@pytest.fixture
def client(own: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(own)) as test_client:
        yield test_client


def wait_for(client: TestClient, run_id: int, *states: str) -> dict[str, Any]:
    for _ in range(500):
        run: dict[str, Any] = client.get(f"/api/runs/{run_id}").json()
        if run["state"] in (states or ("done", "failed", "cancelled")):
            return run
        time.sleep(0.01)
    raise AssertionError(f"Run {run_id} is still {run['state']}")


def start(client: TestClient, **posting: str) -> int:
    response = client.post("/api/runs", json={"posting": posting or {"text": TEXT}})
    assert response.status_code == 202, response.text
    run_id: int = response.json()["id"]
    return run_id


def use(client: TestClient, monkeypatch: pytest.MonkeyPatch, orchestrator: object) -> None:
    state = client.app.state.applypilot  # type: ignore[attr-defined]
    monkeypatch.setattr(state.runs, "_orchestrator_for", lambda setup: orchestrator)


# ---------- runs ----------


def test_a_run_from_pasted_text_to_an_approved_application(client: TestClient) -> None:
    run = wait_for(client, start(client))
    assert run["state"] == "done"
    assert run["title"] == run["result"]["title"] == TEXT.splitlines()[0]
    assert [s["name"] for s in run["steps"]] == [
        "fetch", "parse", "guard", "extract", "match", "write",
    ]  # fmt: skip
    assert all(step["done"] for step in run["steps"])
    assert (run["shown"], run["missing"]) == (2, 1)
    assert "\n".join(line["text"] for line in run["result"]["posting"]) == TEXT.strip()
    assert client.get("/api/applications").json() == []  # nothing is saved before a yes

    edited = {"bullets": [{"text": "My own words."}], "cover_note": "Hello."}
    approval = {"title": "  My   title ", "draft": edited}
    saved = client.post(f"/api/runs/{run['id']}/approve", json=approval).json()
    assert saved["is_new"]
    record = client.get(f"/api/applications/{saved['id']}").json()
    assert record["title"] == "My title"
    assert record["draft"]["bullets"][0]["text"] == "My own words."
    assert record["gaps"] == ["Kubernetes"]
    assert client.get(f"/api/runs/{run['id']}").json()["application_id"] == saved["id"]
    again = client.post(f"/api/runs/{run['id']}/approve", json=approval).json()
    assert again == {"id": saved["id"], "is_new": False}


def test_an_empty_draft_cannot_be_approved(client: TestClient) -> None:
    run = wait_for(client, start(client))
    body = {"title": "x", "draft": {"bullets": [{"text": " "}], "cover_note": ""}}
    assert client.post(f"/api/runs/{run['id']}/approve", json=body).status_code == 422
    assert client.get("/api/applications").json() == []


def test_an_edited_draft_is_checked_like_a_new_one(client: TestClient) -> None:
    run = wait_for(client, start(client))

    def doubtful(note: str) -> list[str]:
        response = client.post(f"/api/runs/{run['id']}/check", json={"cover_note": note})
        found: list[str] = response.json()["doubtful"]
        return found

    assert doubtful("I know Python.") == []
    assert doubtful("I ran Kubernetes for years.") == ["Kubernetes"]


def test_pasting_the_same_posting_twice_is_the_same_posting(client: TestClient) -> None:
    first = wait_for(client, start(client))
    draft = {"cover_note": "Hello."}
    client.post(f"/api/runs/{first['id']}/approve", json={"title": "", "draft": draft})
    second = wait_for(client, start(client, text=f"\n{TEXT}\n"))
    assert second["source"] == first["source"]
    assert any("already saved" in warning for warning in second["result"]["warnings"])


@pytest.mark.parametrize(
    "posting",
    [
        {},
        {"text": "too short"},
        {"url": "https://example.com/job", "text": TEXT},
        {"url": "file:///etc/passwd"},
        {"url": "data/samples/postings/x.txt"},
        {"url": "https://"},
    ],
)
def test_a_posting_is_one_link_or_one_text(client: TestClient, posting: dict[str, str]) -> None:
    assert client.post("/api/runs", json={"posting": posting}).status_code == 422
    assert client.get("/api/runs").json() == []


def test_a_failed_run_says_why(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    class Failing:
        def __init__(self, error: Exception) -> None:
            self.error = error

        def run(self, source: str, approver: object = None) -> None:
            with Tracer().span("extract"):
                raise self.error

    use(client, monkeypatch, Failing(LLMUnavailableError("Start the model server.")))
    run = wait_for(client, start(client))
    assert (run["state"], run["error"]) == ("failed", "Start the model server.")
    assert [(s["name"], s["status"]) for s in run["steps"]] == [("extract", "error")]
    assert client.post(f"/api/runs/{run['id']}/check", json={}).status_code == 409

    use(client, monkeypatch, Failing(KeyError("a bug")))
    assert wait_for(client, start(client))["error"] == UNEXPECTED


class Slow:
    """Waits inside its second step until told to go on."""

    def __init__(self) -> None:
        self.go_on = Event()

    def run(self, source: str, approver: object = None) -> None:
        tracer = Tracer()
        with tracer.span("fetch"):
            pass
        with tracer.span("extract", pages=3):
            self.go_on.wait(5)
        with tracer.span("match"):
            raise AssertionError("a cancelled run must not get here")


def test_runs_wait_their_turn_and_can_be_stopped(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    slow = Slow()
    use(client, monkeypatch, slow)
    first, second = start(client), start(client)
    for _ in range(500):
        run = wait_for(client, first, "running")
        if len(run["steps"]) == 2:
            break
        time.sleep(0.01)
    assert [(s["name"], s["done"]) for s in run["steps"]] == [("fetch", True), ("extract", False)]
    assert run["steps"][1]["attributes"] == {"pages": 3}
    assert client.get(f"/api/runs/{second}").json()["state"] == "queued"
    assert client.delete(f"/api/runs/{first}").status_code == 409

    assert client.post(f"/api/runs/{second}/cancel").json()["state"] == "cancelled"
    client.post(f"/api/runs/{first}/cancel")
    slow.go_on.set()
    assert wait_for(client, first)["state"] == "cancelled"
    assert client.delete(f"/api/runs/{first}").status_code == 204
    assert client.get(f"/api/runs/{first}").status_code == 404


def test_runs_survive_a_restart(own: Settings) -> None:
    with TestClient(create_app(own)) as client:
        done = wait_for(client, start(client))["id"]
        store = client.app.state.applypilot.runs.store  # type: ignore[attr-defined]
        cut_off = store.add(NewRun(source="job.txt", title="Job", setup="default"))
        store.update(cut_off.model_copy(update={"state": "running"}))
        lost = cut_off.id
    with TestClient(create_app(own)) as client:
        assert client.get(f"/api/runs/{done}").json()["result"]["draft"]["bullets"]
        run = client.get(f"/api/runs/{lost}").json()
        assert (run["state"], run["error"]) == ("failed", RESTARTED)


def test_a_comparison_runs_each_setup_on_the_same_posting(client: TestClient) -> None:
    body = {"posting": {"text": TEXT}, "setups": ["default", "skeleton"]}
    runs = client.post("/api/comparisons", json=body).json()
    assert [run["setup"] for run in runs] == ["default", "skeleton"]
    assert len({run["group"] for run in runs}) == len({run["source"] for run in runs}) == 1
    assert {wait_for(client, run["id"])["state"] for run in runs} == {"done"}

    for setups in (["default"], ["default", "default"], ["default", "../../secrets"]):
        assert client.post("/api/comparisons", json={**body, "setups": setups}).status_code == 422


# ---------- tracker ----------


def test_stages_are_kept_with_their_dates(client: TestClient) -> None:
    body = {"posting_source": "job.txt", "skills": [], "gaps": [], "draft": {}}
    saved = client.post("/api/applications", json=body).json()["id"]
    address = f"/api/applications/{saved}"
    assert client.get(address).json()["stage"] == "saved"
    for stage in ("applied", "applied", "interviewing"):
        assert client.patch(address, json={"stage": stage}).json()["stage"] == stage
    history = client.get("/api/applications").json()[0]["history"]
    assert [change["stage"] for change in history] == ["saved", "applied", "interviewing"]

    assert client.patch(address, json={"stage": "hired"}).status_code == 422
    assert client.patch("/api/applications/99", json={"stage": "applied"}).status_code == 404
    assert client.delete(address).status_code == 204
    assert client.delete(address).status_code == 404
    assert client.get(address).status_code == 404


def test_a_draft_can_be_saved_again_after_its_application_was_deleted(client: TestClient) -> None:
    run_id = start(client)
    wait_for(client, run_id)
    approval = {"title": "Job", "draft": {"cover_note": "Hello."}}
    saved = client.post(f"/api/runs/{run_id}/approve", json=approval).json()["id"]
    client.delete(f"/api/applications/{saved}")
    assert client.get(f"/api/runs/{run_id}").json()["application_id"] is None
    assert client.post(f"/api/runs/{run_id}/approve", json=approval).json()["is_new"]


# ---------- resume ----------


def test_an_uploaded_resume_is_used_by_the_next_run(client: TestClient, own: Settings) -> None:
    assert wait_for(client, start(client))["result"]["report"]["matches"][-1]["covered"] is False
    profile = client.put(
        "/api/profile/files/my resume.txt", content=b"- Ran Kubernetes clusters in production"
    ).json()
    assert [(f["name"], f["used"]) for f in profile["files"]] == [
        ("my resume.txt", True),
        ("resume.md", True),
    ]
    run = wait_for(client, start(client))
    kubernetes = [
        m for m in run["result"]["report"]["matches"] if m["requirement"]["skill"] == "Kubernetes"
    ]
    assert kubernetes[0]["covered"]

    left = client.delete("/api/profile/files/my resume.txt").json()
    assert [f["name"] for f in left["files"]] == ["resume.md"]
    assert not (own.profile_dir / "my resume.txt").exists()


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("resume.exe", b"text"),
        ("..%5Cevil.txt", b"text"),
        (".hidden.txt", b"text"),
        ("README.md", b"text"),
        ("example_me.md", b"text"),
        ("con.txt", b"text"),
        ("empty.txt", b"  "),
        ("broken.pdf", b"%PDF-1.7 not really"),
    ],
)
def test_only_readable_resumes_with_plain_names_are_kept(
    client: TestClient, own: Settings, name: str, content: bytes
) -> None:
    before = sorted(own.data_dir.rglob("*"))
    response = client.put(f"/api/profile/files/{name}", content=content)
    assert response.status_code == 422
    assert response.json()["detail"]
    assert sorted(own.data_dir.rglob("*")) == before


def test_a_name_cannot_lead_out_of_the_profile_folder(client: TestClient, own: Settings) -> None:
    outside = own.data_dir / "outside.txt"
    outside.write_text("keep me")
    for name in ("..%2Foutside.txt", "%2E%2E/outside.txt", "..%5Coutside.txt"):
        assert client.delete(f"/api/profile/files/{name}").status_code in (404, 405)
        assert client.put(f"/api/profile/files/{name}", content=b"x").status_code in (404, 405, 422)
    assert outside.read_text() == "keep me"


def test_a_huge_file_is_refused(client: TestClient) -> None:
    assert client.put("/api/profile/files/a.txt", content=b"x" * 5_000_001).status_code == 413


def test_a_file_that_cannot_be_read_is_pointed_out(client: TestClient, own: Settings) -> None:
    (own.profile_dir / "old.doc").write_bytes(b"old Word")
    files = {f["name"]: f for f in client.get("/api/profile").json()["files"]}
    assert "can't be read" in files["old.doc"]["problem"]
    assert files["resume.md"]["problem"] is None


# ---------- playground and settings ----------


def test_setups_and_scoreboard_come_from_the_repo(client: TestClient) -> None:
    setups = {setup["name"]: setup for setup in client.get("/api/setups").json()}
    assert setups["agent-2-coverage"]["components"]["orchestrator"] == "single_agent_coverage"
    assert setups["agent-2-coverage"]["about"].startswith("Orchestration, experiment 2")
    assert "uv run" not in setups["baseline"]["about"]
    assert all(setup["problem"] is None for setup in setups.values())
    board = client.get("/api/scoreboard").json()
    assert "real_test" in [s["name"] for s in board["posting_sets"]]
    assert board["injection"]


def test_samples(client: TestClient, own: Settings) -> None:
    assert client.get("/api/samples").json() == []
    folder = own.data_dir / "samples" / "postings"
    folder.mkdir(parents=True)
    (folder / "job.txt").write_text("Engineer at Acme\n\nPython", encoding="utf-8")
    [sample] = client.get("/api/samples").json()
    assert (sample["name"], sample["title"]) == ("job", "Engineer at Acme")


def test_choices_are_kept_and_checked(own: Settings) -> None:
    with TestClient(create_app(own)) as client:
        choice = {"setup": "skeleton", "model": "other:1b"}
        assert client.put("/api/settings", json=choice).json()["model"] == "other:1b"
        bad = client.put("/api/settings", json={"setup": "nope", "model": None})
        assert bad.status_code == 422
        assert wait_for(client, start(client))["setup"] == "skeleton"
    with TestClient(create_app(own)) as client:
        view = client.get("/api/settings").json()
        assert (view["choices"], view["model"]) == (choice, "other:1b")
        assert view["on_this_computer"]
    own.web_settings_path.write_text('{"setup": "deleted-experiment"}')
    with TestClient(create_app(own)) as client:
        assert client.get("/api/settings").json()["choices"]["setup"] == "default"


def test_an_api_key_is_never_shown(own: Settings) -> None:
    llm = LLMSettings(provider="fake", api_key="top-secret", base_url="https://api.example.com/v1")
    with TestClient(create_app(own.model_copy(update={"llm": llm}))) as client:
        response = client.get("/api/settings")
    assert "top-secret" not in response.text
    assert response.json()["has_api_key"]
    assert not response.json()["on_this_computer"]


@pytest.mark.parametrize(
    ("models", "ready", "message"),
    [
        (["qwen3.5:4b", "nomic-embed-text:latest"], True, "Ready."),
        (["nomic-embed-text:latest"], False, "ollama pull qwen3.5:4b"),
        (None, False, "Can't reach the model server"),
    ],
)
def test_status_says_what_is_missing(
    own: Settings,
    monkeypatch: pytest.MonkeyPatch,
    models: list[str] | None,
    ready: bool,
    message: str,
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if models is None:
            raise httpx.ConnectError("refused")
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json={"data": [{"id": name} for name in models]})

    from applypilot.llm.http import list_models

    monkeypatch.setattr(
        "applypilot.api.settings_page.list_models",
        lambda llm: list_models(llm, httpx.MockTransport(answer)),
    )
    root = own.experiments_dir
    settings = load_experiment(
        root / "match-5-hybrid.toml", own.model_copy(update={"llm": LLMSettings()})
    )
    with TestClient(create_app(settings.model_copy(update={"profile_dir": root}))) as client:
        status = client.get("/api/status").json()
    assert status["ready"] is ready
    assert message in status["message"]
    assert "nomic-embed-text:latest" not in status["installed"]


# ---------- the browser as a way in ----------


def test_other_sites_cannot_change_anything(client: TestClient) -> None:
    body = {"posting_source": "x", "skills": [], "gaps": [], "draft": {}}
    for origin in ("https://evil.example", "null"):
        refused = client.post("/api/applications", json=body, headers={"Origin": origin})
        assert refused.status_code == 403
    assert client.get("/api/applications").json() == []
    own_page = {"Origin": "http://testserver:3000"}
    assert client.post("/api/applications", json=body, headers=own_page).status_code == 201


def test_other_names_for_this_computer_are_refused(client: TestClient) -> None:
    response = client.get("/api/profile", headers={"Host": "evil.example"})
    assert response.status_code == 400


def test_the_built_pages_are_served_next_to_the_api(own: Settings, tmp_path: Path) -> None:
    pages = tmp_path / "out"
    (pages / "tracker").mkdir(parents=True)
    (pages / "index.html").write_text("<h1>Overview</h1>")
    (pages / "tracker" / "index.html").write_text("<h1>Tracker</h1>")
    (pages / "app.js").write_text("1")
    with TestClient(create_app(own.model_copy(update={"web_dir": pages}))) as client:
        assert "Overview" in client.get("/").text
        assert "Tracker" in client.get("/tracker/").text
        script = client.get("/app.js")
        assert script.headers["content-type"].startswith("text/javascript")
        assert script.headers["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/api/runs").json() == []
        assert client.get("/api/nothing-here").status_code == 404


def test_the_web_app_knows_the_api_as_it_is() -> None:
    """If this fails: ``uv run python -m applypilot.api.openapi``, then ``npm run types``."""
    assert (ROOT / "web" / "openapi.json").read_text(encoding="utf-8") == describe()
