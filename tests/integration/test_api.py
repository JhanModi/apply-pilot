from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import applypilot.api.state as state
from applypilot.api.main import create_app
from applypilot.config import Settings
from applypilot.errors import (
    ApplyPilotError,
    ContextLengthError,
    FetchError,
    LLMOutputError,
    LLMUnavailableError,
    TokenLimitError,
    TrackerError,
)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_analyze_saves_nothing_until_the_user_approves(client: TestClient, posting: str) -> None:
    analyzed = client.post("/api/analyze", json={"source": posting})
    assert analyzed.status_code == 200
    body = analyzed.json()
    assert body["status"] == "pending_review"
    assert client.get("/api/applications").json() == []

    approved = {
        "posting_source": body["posting_source"],
        "skills": [r["skill"] for r in body["requirements"]],
        "gaps": ["Kubernetes"],
        "draft": body["draft"],
    }
    saved = client.post("/api/applications", json=approved)
    assert saved.status_code == 201
    assert [a["id"] for a in client.get("/api/applications").json()] == [saved.json()["id"]]


def test_analyze_refuses_files_outside_the_data_folder(client: TestClient) -> None:
    assert client.post("/api/analyze", json={"source": "pyproject.toml"}).status_code == 403


def test_sending_the_same_save_again_is_safe(client: TestClient) -> None:
    body = {"posting_source": "job.txt", "skills": ["SQL"], "gaps": [], "draft": {}}
    first, again = (client.post("/api/applications", json=body) for _ in range(2))
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json() == again.json()
    assert len(client.get("/api/applications").json()) == 1


def test_starts_without_the_models_and_recovers(
    settings: Settings, posting: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    build, model_is_off = state.build_components, True

    def build_if_on(settings: Settings) -> Any:
        if model_is_off:
            raise LLMUnavailableError("Can't reach the model server.")
        return build(settings)

    monkeypatch.setattr(state, "build_components", build_if_on)
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/applications").json() == []
        failed = client.post("/api/analyze", json={"source": posting})
        assert failed.status_code == 503
        assert failed.json() == {"detail": "Can't reach the model server."}

        model_is_off = False
        assert client.post("/api/analyze", json={"source": posting}).status_code == 200


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (LLMUnavailableError, 503),
        (TrackerError, 503),
        (ContextLengthError, 422),
        (TokenLimitError, 422),
        (LLMOutputError, 502),
        (FetchError, 502),
    ],
)
def test_each_failure_has_its_status(
    client: TestClient, error: type[ApplyPilotError], status: int
) -> None:
    class Failing:
        def run(self, source: str, approver: object = None) -> None:
            raise error("What went wrong.")

    client.app.dependency_overrides[state.get_orchestrator] = Failing  # type: ignore[attr-defined]
    response = client.post("/api/analyze", json={"source": "x"})
    assert (response.status_code, response.json()) == (status, {"detail": "What went wrong."})


def test_an_unreadable_resume_is_explained_and_can_be_fixed_while_running(
    settings: Settings, posting: str, tmp_path: Path
) -> None:
    resume = tmp_path / "resume.doc"
    resume.write_bytes(b"old Word")
    with TestClient(
        create_app(settings.model_copy(update={"profile_dir": tmp_path}))
    ) as test_client:
        refused = test_client.post("/api/analyze", json={"source": posting})
        assert refused.status_code == 503
        assert "resume.doc is in a format that can't be read" in refused.json()["detail"]
        resume.rename(tmp_path / "resume.txt")
        assert test_client.post("/api/analyze", json={"source": posting}).status_code == 200
