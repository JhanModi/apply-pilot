"""What the playground compares: the setups, the sample postings and the eval results."""

from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

from applypilot.api.state import DEFAULT_SETUP, StateDep
from applypilot.config import ComponentSettings
from applypilot.ingest.parsers import tidy_title
from applypilot.scoreboard import Scoreboard, load_scoreboard

router = APIRouter(tags=["playground"])


class Setup(BaseModel):
    """One way to put the stages together: an experiment file, or your settings as they are."""

    name: str
    about: str
    components: ComponentSettings
    problem: str | None = None  # why it can't be used


class Sample(BaseModel):
    name: str
    title: str
    text: str


@router.get("/setups")
def list_setups(state: StateDep) -> list[Setup]:
    setups = [
        Setup(
            name=DEFAULT_SETUP,
            about="The best setup measured so far, or what your .env file says.",
            components=state.workshop.settings(DEFAULT_SETUP).components,
        )
    ]
    for name, path in state.workshop.setups().items():
        try:
            components, problem = state.workshop.settings(name).components, None
        except (ValueError, OSError) as exc:
            components, problem = ComponentSettings(), f"The file can't be used: {exc}"
        setups.append(
            Setup(name=name, about=_first_comment(path), components=components, problem=problem)
        )
    return setups


def _first_comment(path: Path) -> str:
    """Experiment files start with a comment that says what they try."""
    words: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#") or line.startswith("#   "):  # the end, or a command
            break
        words.append(line.lstrip("# "))
    return " ".join(words)


@router.get("/samples")
def list_samples(state: StateDep) -> list[Sample]:
    """Made-up postings that come with the project."""
    folder = state.settings.data_dir / "samples" / "postings"
    samples = []
    for path in sorted(folder.glob("*.txt")):
        text = path.read_text(encoding="utf-8", errors="replace").strip()
        title = tidy_title(text.partition("\n")[0])
        samples.append(Sample(name=path.stem, title=title, text=text))
    return samples


@router.get("/scoreboard")
def get_scoreboard(state: StateDep) -> Scoreboard:
    return load_scoreboard(state.settings.scoreboard_path)
