"""Loads your own material (resume, project READMEs, course notes) as trusted documents."""

import logging
from collections.abc import Sequence
from pathlib import Path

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
    if not profile_dir.is_dir():
        return []
    files = []
    for path in sorted(profile_dir.rglob("*")):
        # Word keeps a "~$resume.docx" next to a file that is open.
        if not path.is_file() or path.name.startswith((".", "~$")):
            continue
        if path.suffix.lower() in OTHER_RESUME_FORMATS:
            raise ProfileError(
                f"{path.name} is in a format that can't be read. Save it as PDF, .docx, .md or "
                f".txt in {profile_dir}, and remove the original from there."
            )
        if path.suffix.lower() not in READERS:
            logger.warning("Skipped %s: only PDF, .docx, .md and .txt files are read", path.name)
        elif path.name.lower() != "readme.md":
            files.append(path)
    own = [path for path in files if not path.name.startswith(EXAMPLE_PREFIX)]
    return [
        Document(source=path.as_posix(), text=read_profile_file(path), trust="trusted")
        for path in (own or files)
    ]


def is_example(profile: Sequence[Document]) -> bool:
    """True when these are the made-up example files, not anything of yours."""
    return bool(profile) and all(
        Path(doc.source).name.startswith(EXAMPLE_PREFIX) for doc in profile
    )
