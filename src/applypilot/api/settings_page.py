"""Which model and setup the web app uses, and whether the models answer."""

import ipaddress
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from applypilot.api.state import Choices, StateDep
from applypilot.errors import LLMError
from applypilot.llm.http import list_models

router = APIRouter(tags=["settings"])


class SettingsView(BaseModel):
    """Never holds an API key, only whether there is one."""

    choices: Choices
    model: str
    server: str
    has_api_key: bool
    on_this_computer: bool  # the model and embedding servers both are
    embedding_model: str
    max_tokens: int


class ModelStatus(BaseModel):
    ready: bool
    message: str  # what to do about it, when not ready
    installed: list[str]  # models you can pick


@router.get("/settings")
def get_settings_view(state: StateDep) -> SettingsView:
    settings = state.workshop.settings()
    servers = (settings.llm.base_url, settings.embedding.base_url)
    return SettingsView(
        choices=state.workshop.choices,
        model=settings.llm.model,
        server=settings.llm.base_url,
        has_api_key=settings.llm.api_key is not None,
        on_this_computer=all(_is_local(url) for url in servers),
        embedding_model=settings.embedding.model,
        max_tokens=settings.components.max_tokens,
    )


@router.put("/settings")
def change_settings(choices: Choices, state: StateDep) -> SettingsView:
    try:
        state.workshop.choose(choices)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return get_settings_view(state)


@router.get("/status")
def get_status(state: StateDep) -> ModelStatus:
    """Asks the model server what it has. It doesn't load a model, so it is quick."""
    settings = state.workshop.settings()
    if settings.llm.provider == "fake":
        return ModelStatus(ready=True, message="No model needed.", installed=[])
    try:
        models = list_models(settings.llm)
    except LLMError as exc:
        return ModelStatus(ready=False, message=str(exc), installed=[])
    needed = [settings.llm.model]
    if settings.components.embedder == "openai_compat" and (
        settings.embedding.base_url == settings.llm.base_url
    ):
        needed.append(settings.embedding.model)
    missing = [name for name in needed if not {name, f"{name}:latest"} & set(models)]
    message = "Ready."
    if missing:
        message = f"Not installed: {', '.join(missing)}. Run: ollama pull {missing[0]}"
    chat_models = [name for name in models if "embed" not in name]
    return ModelStatus(ready=not missing, message=message, installed=chat_models)


def _is_local(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host in ("localhost", "host.docker.internal"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
