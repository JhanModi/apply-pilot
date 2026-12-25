"""What the API's routes share, built once when the server starts."""

from contextlib import suppress
from pathlib import Path
from threading import Lock
from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel, ValidationError

from applypilot.components import build_components
from applypilot.config import Settings, load_experiment
from applypilot.interfaces import Orchestrator, Tracker
from applypilot.orchestration import build_orchestrator
from applypilot.runs import RunQueue, RunStore
from applypilot.tracker.sqlite import SQLiteTracker

DEFAULT_SETUP = "default"  # the settings as they are, without an experiment file


class Choices(BaseModel):
    """What you picked on the settings page. None means: what .env or the defaults say."""

    setup: str = DEFAULT_SETUP
    model: str | None = None


class Workshop:
    """Builds the orchestrator for a setup when it is first needed, because indexing your
    profile takes the embedding model. If that fails, the next request tries again.

    Everything it built is thrown away when the profile or the settings change.
    """

    def __init__(self, base: Settings) -> None:
        self._base = base
        self._built: dict[str, Orchestrator] = {}
        self._lock = Lock()  # requests run in threads: only one of them should build
        self.choices = Choices()
        with suppress(OSError, ValidationError):  # missing or damaged: start from the defaults
            saved = Choices.model_validate_json(base.web_settings_path.read_text("utf-8"))
            known = saved.setup in {DEFAULT_SETUP, *self.setups()}  # its file may be gone
            self.choices = saved if known else saved.model_copy(update={"setup": DEFAULT_SETUP})

    def setups(self) -> dict[str, Path]:
        """Every experiment file by name. A setup is looked up here, never opened by a path
        somebody sent."""
        return {path.stem: path for path in sorted(self._base.experiments_dir.glob("*.toml"))}

    def settings(self, setup: str | None = None) -> Settings:
        """The settings a run with this setup uses. ValueError if there is no such setup."""
        base, model = self._base, self.choices.model
        if model is not None:
            llm = base.llm.model_copy(update={"model": model})
            base = base.model_copy(update={"llm": llm})
        name = setup or self.choices.setup
        if name == DEFAULT_SETUP:
            return base
        path = self.setups().get(name)
        if path is None:
            raise ValueError(f"There is no setup called {name!r}.")
        return load_experiment(path, base)

    def orchestrator(self, setup: str | None = None) -> Orchestrator:
        name = setup or self.choices.setup
        with self._lock:
            if name not in self._built:
                self._built[name] = build_orchestrator(build_components(self.settings(name)))
            return self._built[name]

    def choose(self, choices: Choices) -> None:
        if choices.setup != DEFAULT_SETUP and choices.setup not in self.setups():
            raise ValueError(f"There is no setup called {choices.setup!r}.")
        path = self._base.web_settings_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(choices.model_dump_json(indent=2), encoding="utf-8")
        self.choices = choices
        self.start_over()

    def start_over(self) -> None:
        with self._lock:
            self._built.clear()


class State:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.tracker: Tracker = SQLiteTracker(settings.db_path)
        self.workshop = Workshop(settings)
        self.runs = RunQueue(RunStore(settings.db_path), self.workshop.orchestrator)


def get_state(request: Request) -> State:
    state: State = request.app.state.applypilot
    return state


def get_orchestrator(request: Request) -> Orchestrator:
    return get_state(request).workshop.orchestrator()


StateDep = Annotated[State, Depends(get_state)]
OrchestratorDep = Annotated[Orchestrator, Depends(get_orchestrator)]
