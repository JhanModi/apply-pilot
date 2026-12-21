"""Loads your own material (resume, project READMEs, course notes) as trusted documents."""

from pathlib import Path

from applypilot.schemas import Document

PROFILE_SUFFIXES = {".md", ".txt"}
EXAMPLE_PREFIX = "example_"


def load_profile(profile_dir: Path) -> list[Document]:
    """Every .md or .txt file under ``profile_dir``, except README.md.

    The committed ``example_*`` files are used only until you add files of your own, so the
    demo works out of the box but never mixes with your real resume.
    """
    if not profile_dir.is_dir():
        return []
    files = sorted(
        path
        for path in profile_dir.rglob("*")
        if path.is_file()
        and path.suffix.lower() in PROFILE_SUFFIXES
        and path.name.lower() != "readme.md"
    )
    own = [path for path in files if not path.name.startswith(EXAMPLE_PREFIX)]
    return [
        Document(source=path.as_posix(), text=path.read_text(encoding="utf-8"), trust="trusted")
        for path in (own or files)
    ]
