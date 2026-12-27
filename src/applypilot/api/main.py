"""The web app and its HTTP API.

    uv run applypilot web        ->  http://localhost:8000        (API docs: /docs)

Human approval over HTTP is two calls: a run returns a draft and saves nothing; the client
shows it to the user and calls ``/approve`` only after they agree.

The server starts, and saved applications stay readable, even while the model server is off:
only runs need it, and they say so until it is back.
"""

import logging
import mimetypes
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from applypilot import __version__
from applypilot.api import applications, playground, profile, runs, settings_page
from applypilot.api.state import State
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
from applypilot.observability.log import setup_logging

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

# Postings are strangers' text. React shows it as text, never as HTML; should that ever fail,
# this still keeps anything in it from loading or sending something elsewhere.
PAGE_RULES = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
    "form-action 'none'; object-src 'none'"
)
API_DOCS = ("/docs", "/redoc")  # FastAPI's own pages load their script from a CDN

# Windows can have ".js" down as plain text, and browsers refuse to run that.
mimetypes.add_type("text/javascript", ".js")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        setup_logging(settings.log_level)
        state = app.state.applypilot = State(settings)
        try:
            state.workshop.orchestrator()
        except (LLMError, ProfileError, ValueError) as exc:
            logger.warning("Started, but not ready to draft yet: %s", exc)
        yield
        state.runs.close()

    app = FastAPI(title="ApplyPilot", version=__version__, lifespan=lifespan)

    @app.exception_handler(ApplyPilotError)
    def explain(request: Request, exc: ApplyPilotError) -> JSONResponse:
        code = STATUS.get(type(exc), status.HTTP_502_BAD_GATEWAY)
        return JSONResponse({"detail": str(exc)}, status_code=code)

    @app.middleware("http")
    async def protect(
        request: Request, answer: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Other sites may not change anything here through your browser."""
        origin = request.headers.get("origin")
        changes = request.method not in ("GET", "HEAD", "OPTIONS")
        if changes and origin and urlsplit(origin).hostname not in settings.allowed_hosts:
            return JSONResponse(
                {"detail": "Requests from other sites are not allowed."},
                status_code=status.HTTP_403_FORBIDDEN,
            )
        response = await answer(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith(API_DOCS):
            response.headers["Content-Security-Policy"] = PAGE_RULES
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    api = APIRouter(prefix="/api")
    for part in (runs, applications, profile, playground, settings_page):
        api.include_router(part.router)
    app.include_router(api)

    if settings.web_dir.is_dir():  # last: it answers every address that is left
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app


app = create_app()
