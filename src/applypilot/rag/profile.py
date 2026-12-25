"""Loads your own material (resume, project READMEs, course notes) as trusted documents."""

import logging
import re
import shutil
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import BaseModel

from applypilot.errors import ProfileError
from applypilot.rag.readers import READERS, read_profile_file
from applypilot.schemas import Document

logger = logging.getLogger(__name__)

EXAMPLE_PREFIX = "example_"
# Other formats a resume may well be in. Skipping one silently would leave it out of every
# application, so they are an error instead.
OTHER_RESUME_FORMATS = {".doc", ".odt", ".rtf", ".pages"}


def load_profile(profile_dir: Path) -> list[Document]:
    """Every PDF, Word, Markdown or text file under ``profile_dir``, except README.md.

    The committed ``example_*`` files are used only until you add files of your own, so the
    demo works out of the box but never mixes with your real resume.
    """
    files = []
    for path in _files_in(profile_dir):
        if path.suffix.lower() in OTHER_RESUME_FORMATS:
            raise ProfileError(
                f"{path.name} is in a format that can't be read. Save it as PDF, .docx, .md or "
                f".txt in {profile_dir}, and remove the original from there."
            )
        if path.suffix.lower() not in READERS:
            logger.warning("Skipped %s: only PDF, .docx, .md and .txt files are read", path.name)
        else:
            files.append(path)
    own = [path for path in files if not path.name.startswith(EXAMPLE_PREFIX)]
    return [
        Document(source=path.as_posix(), text=read_profile_file(path), trust="trusted")
        for path in (own or files)
    ]


def _files_in(profile_dir: Path) -> list[Path]:
    # Word keeps a "~$resume.docx" next to a file that is open.
    return [
        path
        for path in sorted(profile_dir.rglob("*"))
        if path.is_file()
        and not path.name.startswith((".", "~$"))
        and path.name.lower() != "readme.md"
    ]


class ProfileFile(BaseModel):
    """One file in the profile folder, as the web app shows it."""

    name: str  # its path inside the folder
    size: int
    example: bool
    used: bool  # not: other formats, and the example once you have a file of your own
    text: str = ""  # what was read from it
    problem: str | None = None  # why nothing could be read


def describe_profile(profile_dir: Path) -> list[ProfileFile]:
    """Every file, readable or not. Unlike ``load_profile``, one bad file is not an error:
    this is where you find out which one it is."""
    found: list[ProfileFile] = []
    for path in _files_in(profile_dir):
        example = path.name.startswith(EXAMPLE_PREFIX)
        text, problem = "", None
        if path.suffix.lower() in READERS:
            try:
                text = read_profile_file(path)
            except ProfileError as exc:
                problem = str(exc)
        else:
            problem = "This format can't be read. Use PDF, .docx, .md or .txt."
        name = path.relative_to(profile_dir).as_posix()
        size = path.stat().st_size
        used = problem is None
        found.append(
            ProfileFile(
                name=name, size=size, example=example, used=used, text=text, problem=problem
            )
        )
    has_own = any(file.used and not file.example for file in found)
    return [
        file.model_copy(update={"used": file.used and not (file.example and has_own)})
        for file in found
    ]


ALLOWED_NAME = re.compile(r"[\w][\w .()&,'+-]{0,120}\.(?:pdf|docx|md|txt)", re.IGNORECASE)
RESERVED_ON_WINDOWS = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)\.", re.IGNORECASE)
MAX_FILE_BYTES = 5_000_000


def add_profile_file(profile_dir: Path, name: str, content: bytes) -> Path:
    """Keep an uploaded file, but only if it can be read: a broken one would stop every run.
    A file with the same name is replaced."""
    if (
        not ALLOWED_NAME.fullmatch(name)
        or RESERVED_ON_WINDOWS.match(name)
        or name.lower() == "readme.md"
        or name.startswith(EXAMPLE_PREFIX)
    ):
        raise ProfileError(
            "That file name can't be used. Upload a PDF, .docx, .md or .txt file with a plain "
            "name, such as resume.pdf."
        )
    if len(content) > MAX_FILE_BYTES:
        raise ProfileError(f"{name} is larger than {MAX_FILE_BYTES // 1_000_000} MB.")
    target = profile_dir / name
    with TemporaryDirectory() as folder:
        checked = Path(folder) / name
        checked.write_bytes(content)
        if not read_profile_file(checked).strip():
            raise ProfileError(f"{name} is empty.")
        profile_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(checked, target)
    return target


def remove_profile_file(profile_dir: Path, name: str) -> bool:
    """Delete one of your own files. False if there is no such file. Only names the folder
    really has are accepted, so a name can't lead out of it."""
    own = {file.name for file in describe_profile(profile_dir) if not file.example}
    if name not in own:
        return False
    (profile_dir / name).unlink()
    return True


def is_example(profile: Sequence[Document]) -> bool:
    """True when these are the made-up example files, not anything of yours."""
    return bool(profile) and all(
        Path(doc.source).name.startswith(EXAMPLE_PREFIX) for doc in profile
    )
