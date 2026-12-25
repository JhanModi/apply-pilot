"""Starting, following and approving runs."""

import hashlib
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from applypilot.api.state import OrchestratorDep, State, StateDep
from applypilot.ingest.parsers import tidy_title
from applypilot.orchestration.steps import doubtful_in_draft
from applypilot.runs import NewRun, Run, RunSummary
from applypilot.schemas import Draft, RunResult

router = APIRouter(tags=["runs"])


class AnalyzeRequest(BaseModel):
    source: str = Field(examples=["data/samples/postings/ml_engineer_coop.txt"])


@router.post("/analyze")
def analyze(body: AnalyzeRequest, orchestrator: OrchestratorDep) -> RunResult:
    """For scripts: wait for one run and return its draft. Nothing is saved."""
    try:
        return orchestrator.run(body.source, approver=None)
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:  # too large, too many redirects, no text
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


class Posting(BaseModel):
    """A link, or the text itself."""

    url: str | None = Field(default=None, max_length=2000)
    text: str | None = Field(default=None, min_length=40, max_length=100_000)


class StartRun(BaseModel):
    posting: Posting
    setup: str | None = None  # None: the one picked in the settings


class StartComparison(BaseModel):
    posting: Posting
    setups: list[str] = Field(min_length=2, max_length=3)


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED)
def start_run(body: StartRun, state: StateDep) -> RunSummary:
    setup = body.setup or state.workshop.choices.setup
    _check_setups(state, [setup])
    source, title = _keep_posting(state, body.posting)
    return state.runs.start(NewRun(source=source, title=title, setup=setup)).summary()


@router.post("/comparisons", status_code=status.HTTP_202_ACCEPTED)
def start_comparison(body: StartComparison, state: StateDep) -> list[RunSummary]:
    """The same posting through two or three setups, one after the other."""
    if len(set(body.setups)) != len(body.setups):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Pick different setups.")
    _check_setups(state, body.setups)
    source, title = _keep_posting(state, body.posting)
    group = uuid4().hex
    return [
        state.runs.start(
            NewRun(source=source, title=title, setup=setup, kind="comparison", group=group)
        ).summary()
        for setup in body.setups
    ]


def _check_setups(state: State, setups: list[str]) -> None:
    for setup in setups:
        try:
            state.workshop.settings(setup)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def _keep_posting(state: State, posting: Posting) -> tuple[str, str]:
    """What to hand to the fetcher, and a name to show until the real title is known.

    Pasted text is stored under a name made from its content, so pasting the same posting
    twice counts as the same posting ("you already saved this one").
    """
    if (posting.url is None) == (posting.text is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Send either a link or the posting's text."
        )
    if posting.url is not None:
        url = posting.url.strip()
        site = urlsplit(url).hostname
        if not url.lower().startswith(("http://", "https://")) or not site:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "A link has to start with http:// or https://.",
            )
        return url, site.removeprefix("www.")
    text = (posting.text or "").strip()
    name = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    path: Path = state.settings.data_dir / "postings" / "pasted" / f"{name}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path.as_posix(), tidy_title(text.partition("\n")[0])


@router.get("/runs")
def list_runs(
    state: StateDep, limit: Annotated[int, Query(ge=1, le=200)] = 100
) -> list[RunSummary]:
    return state.runs.recent(limit)


@router.get("/runs/{run_id}")
def get_run(run_id: int, state: StateDep) -> Run:
    return _run(state, run_id)


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: int, state: StateDep) -> RunSummary:
    run = state.runs.cancel(run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There is no such run.")
    return run.summary()


@router.delete("/runs/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_run(run_id: int, state: StateDep) -> None:
    """Throw a draft away. An application saved from it stays."""
    if _run(state, run_id).state in ("queued", "running"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Stop the run first.")
    state.runs.store.delete(run_id)


class DraftCheck(BaseModel):
    doubtful: list[str]  # skills it mentions that your profile lacks or never names


@router.post("/runs/{run_id}/check")
def check_draft(run_id: int, draft: Draft, state: StateDep) -> DraftCheck:
    """The check a new draft gets, for the one you are editing."""
    result = _finished(state, run_id)
    return DraftCheck(
        doubtful=doubtful_in_draft(result.model_copy(update={"draft": draft})),
    )


class Approval(BaseModel):
    title: str = Field(max_length=200)
    draft: Draft


class Saved(BaseModel):
    id: int
    is_new: bool


@router.post("/runs/{run_id}/approve")
def approve_run(run_id: int, body: Approval, state: StateDep) -> Saved:
    """You read the draft, maybe changed it, and said yes: this is what puts it in the
    tracker. The skills and gaps are the run's own, not whatever the client sends."""
    result = _finished(state, run_id)
    if body.draft.is_empty():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The draft is empty, so there is nothing to save.",
        )
    title = tidy_title(body.title) or result.title
    application = result.model_copy(update={"draft": body.draft, "title": title}).to_application()
    receipt = state.tracker.save(application, "approved")
    run = _run(state, run_id)
    state.runs.store.update(run.model_copy(update={"application_id": receipt.id, "title": title}))
    return Saved(id=receipt.id, is_new=receipt.is_new)


def _run(state: State, run_id: int) -> Run:
    run = state.runs.get(run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There is no such run.")
    return run


def _finished(state: State, run_id: int) -> RunResult:
    result = _run(state, run_id).result
    if result is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This run has no draft.")
    return result
