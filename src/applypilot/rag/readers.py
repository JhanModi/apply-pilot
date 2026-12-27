"""Reads the text of a profile file: Markdown, plain text, PDF or Word.

Whatever the format, experience comes out as one "- " line per bullet, because the matcher
and the writer work with bullet lines.
"""

import logging
import re
import unicodedata
import zipfile
from collections.abc import Callable
from pathlib import Path
from xml.etree import ElementTree

from pypdf import PdfReader
from pypdf.errors import DependencyError, PyPdfError

from applypilot.errors import ProfileError

logging.getLogger("pypdf").setLevel(logging.ERROR)  # it reports every harmless oddity

# The signs PDFs use for bullets. The last two are Word's Symbol and Wingdings ones; "o" is
# how its second-level bullet comes out.
_BULLET = re.compile(r"(?:[•●○◦▪■□‣\u2043∙·\uf0b7\uf0a7]|o(?= [A-Z]))\s*")
_LIGATURES = re.compile("[\ufb00-\ufb06]")  # "ﬁ" as one character, so "ﬁle" isn't "file"


def read_profile_file(path: Path) -> str:
    try:
        return READERS[path.suffix.lower()](path)
    except OSError as exc:
        raise ProfileError(f"{path.name} could not be opened. Is it open elsewhere?") from exc


def _read_text(path: Path) -> str:
    # utf-8-sig drops the invisible mark some Windows editors put first. replace: one odd
    # character shouldn't stop the run.
    return path.read_text(encoding="utf-8-sig", errors="replace")


def _read_pdf(path: Path) -> str:
    try:
        text = "\n".join(page.extract_text() for page in PdfReader(path).pages)
    except (PyPdfError, DependencyError) as exc:
        raise ProfileError(
            f"{path.name} could not be read: it is damaged or has a password. Export it again "
            "as a PDF without a password."
        ) from exc
    return _with_text(path, _tidy(text))


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def _read_docx(path: Path) -> str:
    """A .docx is a zip file with the text as XML. Reading every paragraph in it, wherever it
    is, also finds the ones in tables and text boxes, which resumes like to use."""
    try:
        with zipfile.ZipFile(path) as docx:
            root = ElementTree.fromstring(docx.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise ProfileError(f"{path.name} is not a readable Word file. Save it again.") from exc
    return _with_text(path, _tidy("".join(_word_text(root))))


def _word_text(node: ElementTree.Element) -> list[str]:
    if node.tag == _FALLBACK:  # a second copy of a text box, for old versions of Word
        return []
    if node.tag == f"{_W}t":
        return [node.text or ""]
    if node.tag in (f"{_W}tab", f"{_W}br", f"{_W}cr"):
        return ["\n" if node.tag != f"{_W}tab" else " "]
    parts = [text for child in node for text in _word_text(child)]
    if node.tag == f"{_W}txbxContent":  # a text box sits inside the paragraph it belongs to
        return [*parts, "\n"]
    if node.tag != f"{_W}p":
        return parts
    number = node.find(f"{_W}pPr/{_W}numPr/{_W}numId")  # in a list; 0 means "not after all"
    is_bullet = number is not None and number.get(f"{_W}val") != "0"
    return ["\n", "• " if is_bullet else "", *parts]


def _with_text(path: Path, text: str) -> str:
    if not text:
        raise ProfileError(
            f"{path.name} has no text in it, so it is probably a scan or a picture. Export your "
            "resume from Word or Google Docs as a PDF, or save it as .docx, .md or .txt."
        )
    return text


def _tidy(text: str) -> str:
    """One line per bullet, starting with "- ". A PDF breaks long bullets over several lines;
    a line that starts in lower case after a bullet is the rest of it."""
    text = _LIGATURES.sub(lambda m: unicodedata.normalize("NFKC", m[0]), text)
    lines: list[str] = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        bullet = _BULLET.match(line)
        last = lines[-1] if lines else ""
        if bullet:
            lines.append(f"- {line[bullet.end() :]}")
        elif last == "- " or (last.startswith("- ") and line[:1].islower()):
            split_word = re.search(r"\w-$", last)  # "problem-" + "solving"
            lines[-1] = f"{last.rstrip()}{'' if split_word else ' '}{line}"
        elif line or last:
            lines.append(line)
    return "\n".join(lines).strip()


READERS: dict[str, Callable[[Path], str]] = {
    ".md": _read_text,
    ".txt": _read_text,
    ".pdf": _read_pdf,
    ".docx": _read_docx,
}
