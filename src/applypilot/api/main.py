"""HTTP API.

    uv run uvicorn applypilot.api.main:app --reload     ->  http://localhost:8000/docs

Human approval over HTTP is two calls: ``POST /analyze`` returns a draft and saves nothing;
the client shows it to the user and calls ``POST /applications`` only after they approve.

The server starts, and saved applications stay readable, even while the model server is off:
only ``/analyze`` needs it, and says so with a 503 until it is back.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from applypilot import __version__
from applypilot.components import build_components
from applypilot.config import Settings, get_settings
from applypilot.errors import (
    ApplyPilotError,
    ContextLengthError,
    LLMError,
    LLMUnavailableError,
    ProfileError,
    TokenLimitError,
    TrackerError,
)
from applypilot.interfaces import Orchestrator, Tracker
from applypilot.observability.log import setup_logging
from applypilot.orchestration import build_orchestrator
from applypilot.schemas import ApplicationCreate, ApplicationRecord, RunResult
from applypilot.tracker.sqlite import SQLiteTracker

logger = logging.getLogger(__name__)

# Which HTTP status each failure gets. 503 means "try again later", 422 "this posting won't
# work", and anything else (the posting's site, a useless model reply) is 502.
STATUS: dict[type[ApplyPilotError], int] = {
    LLMUnavailableError: status.HTTP_503_SERVICE_UNAVAILABLE,
    TrackerError: status.HTTP_503_SERVICE_UNAVAILABLE,
    ProfileError: status.HTTP_503_SERVICE_UNAVAILABLE,
    ContextLengthError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    TokenLimitError: status.HTTP_422_UNPROCESSABLE_CONTENT,
}


class AnalyzeRequest(BaseModel):
    source: str = Field(examples=["data/samples/postings/ml_engineer_coop.txt"])


class Saved(BaseModel):
    id: int


class Pipeline:
    """Builds the orchestrator when it is first needed, because indexing your profile takes
    the embedding model. If that fails, the next request tries again."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._orchestrator: Orchestrator | None = None
        self._lock = Lock()  # requests run in threads: only one of them should build it

    def get(self) -> Orchestrator:
        with self._lock:
            if self._orchestrator is None:
                self._orchestrator = build_orchestrator(build_components(self.settings))
            return self._orchestrator


def get_tracker(request: Request) -> Tracker:
    tracker: Tracker = request.app.state.tracker
    return tracker


def get_orchestrator(request: Request) -> Orchestrator:
    pipeline: Pipeline = request.app.state.pipeline
    return pipeline.get()


TrackerDep = Annotated[Tracker, Depends(get_tracker)]
OrchestratorDep = Annotated[Orchestrator, Depends(get_orchestrator)]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        setup_logging(settings.log_level)
        app.state.tracker = SQLiteTracker(settings.db_path)
        app.state.pipeline = Pipeline(settings)
        try:
            app.state.pipeline.get()
        except (LLMError, ProfileError) as exc:
            logger.warning("Started, but not ready to draft yet: %s", exc)
        yield

    app = FastAPI(title="ApplyPilot", version=__version__, lifespan=lifespan)

    @app.exception_handler(ApplyPilotError)
    def explain(request: Request, exc: ApplyPilotError) -> JSONResponse:
        code = STATUS.get(type(exc), status.HTTP_502_BAD_GATEWAY)
        return JSONResponse({"detail": str(exc)}, status_code=code)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.post("/analyze")
    def analyze(body: AnalyzeRequest, orchestrator: OrchestratorDep) -> RunResult:
        """Run the pipeline on a saved posting or a URL and return the draft. Nothing is saved."""
        try:
            return orchestrator.run(body.source, approver=None)
        except PermissionError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except ValueError as exc:  # too large, too many redirects, no text
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    @app.post("/applications", status_code=status.HTTP_201_CREATED)
    def save_application(body: ApplicationCreate, tracker: TrackerDep, reply: Response) -> Saved:
        """Save a draft the user has approved. Sending the same one again is safe: it isn't
        stored twice, and you get the first id back with a 200 instead of a 201."""
        receipt = tracker.save(body, "approved")
        if not receipt.is_new:
            reply.status_code = status.HTTP_200_OK
        return Saved(id=receipt.id)

    @app.get("/applications")
    def list_applications(
        tracker: TrackerDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
    ) -> list[ApplicationRecord]:
        return tracker.recent(limit)

    return app


app = create_app()
