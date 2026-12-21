"""HTTP API.

    uv run uvicorn applypilot.api.main:app --reload     ->  http://localhost:8000/docs

Human approval over HTTP is two calls: ``POST /analyze`` returns a draft and saves nothing;
the client shows it to the user and calls ``POST /applications`` only after they approve.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from applypilot import __version__
from applypilot.components import Components, build_components
from applypilot.config import Settings, get_settings
from applypilot.interfaces import Orchestrator
from applypilot.llm.structured import LLMOutputError
from applypilot.observability.log import setup_logging
from applypilot.orchestration import build_orchestrator
from applypilot.schemas import ApplicationCreate, ApplicationRecord, RunResult


class AnalyzeRequest(BaseModel):
    source: str = Field(examples=["data/samples/postings/ml_engineer_coop.txt"])


class Created(BaseModel):
    id: int


def get_components(request: Request) -> Components:
    components: Components = request.app.state.components
    return components


def get_orchestrator(request: Request) -> Orchestrator:
    orchestrator: Orchestrator = request.app.state.orchestrator
    return orchestrator


ComponentsDep = Annotated[Components, Depends(get_components)]
OrchestratorDep = Annotated[Orchestrator, Depends(get_orchestrator)]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        setup_logging(settings.log_level)
        components = build_components(settings)
        app.state.components = components
        app.state.orchestrator = build_orchestrator(components)
        yield

    app = FastAPI(title="ApplyPilot", version=__version__, lifespan=lifespan)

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
        except ValueError as exc:  # too large, too many redirects, unknown host
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
        except (httpx.HTTPError, LLMOutputError) as exc:  # the posting site or the model
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

    @app.post("/applications", status_code=status.HTTP_201_CREATED)
    def save_application(body: ApplicationCreate, components: ComponentsDep) -> Created:
        """Save a draft the user has approved."""
        return Created(id=components.tracker.save(body, "approved"))

    @app.get("/applications")
    def list_applications(
        components: ComponentsDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
    ) -> list[ApplicationRecord]:
        return components.tracker.recent(limit)

    return app


app = create_app()
