"""Parsers turn a raw posting into clean text."""

import json
import re
from collections.abc import Iterator
from html import unescape
from html.parser import HTMLParser
from typing import Any

from applypilot.schemas import Document


class PlainTextParser:
    """Normalizes line endings and blank lines. That's all."""

    def parse(self, doc: Document) -> Document:
        lines = [line.rstrip() for line in doc.text.replace("\r\n", "\n").split("\n")]
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        return doc.model_copy(update={"text": text})


_LOOKS_LIKE_HTML = re.compile(r"<(html|body|div|p|ul|li|h[1-6]|br|span|section)\b", re.I)
_SKIP = {"script", "style", "noscript", "template", "svg", "head"}
_BLOCK = {
    "p", "div", "br", "li", "ul", "ol", "tr", "section", "article", "header", "footer",
    "h1", "h2", "h3", "h4", "h5", "h6",
}  # fmt: skip


class _TextCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)  # turns &amp; into &
        self.parts: list[str] = []
        self.data_blocks: list[str] = []  # JSON-LD: facts about the page, for search engines
        self._in_data_block = False
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script" and (dict(attrs).get("type") or "").lower() == "application/ld+json":
            self._in_data_block = True
            self.data_blocks.append("")
        if tag in _SKIP:
            self._skip_depth += 1
        elif tag in _BLOCK:
            self.parts.append("\n- " if tag == "li" else "\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_data_block = False
        if tag in _SKIP:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_data_block:
            self.data_blocks[-1] += data
        elif not self._skip_depth:
            self.parts.append(data)

    def text(self) -> str:
        return "\n".join(" ".join(line.split()) for line in "".join(self.parts).split("\n"))


def _read_html(page: str) -> _TextCollector:
    collector = _TextCollector()
    collector.feed(page)
    collector.close()
    return collector


def _items(data: Any) -> Iterator[dict[str, Any]]:
    """The entries of one JSON-LD block: a single one, a list, or a list under "@graph"."""
    if isinstance(data, list):
        for item in data:
            yield from _items(item)
    elif isinstance(data, dict):
        yield data
        yield from _items(data.get("@graph"))


MIN_JOB_DATA_CHARS = 500


def _job_data(blocks: list[str]) -> str | None:
    """The posting from the page's schema.org ``JobPosting`` data, if there is a full one.

    Job sites add it for search engines. It is the whole posting without menus and footers,
    and on pages drawn by JavaScript (Ashby) it is the only copy in the page.
    """
    for block in blocks:
        try:
            items = list(_items(json.loads(block, strict=False)))
        except ValueError:
            continue
        for item in items:
            types, description = item.get("@type"), item.get("description")
            if "JobPosting" not in (types if isinstance(types, list) else [types]):
                continue
            if not isinstance(description, str):
                continue
            if not _LOOKS_LIKE_HTML.search(description):
                description = unescape(description)  # some sites escape their HTML twice
            text = _read_html(description).text()
            if len(text) < MIN_JOB_DATA_CHARS:
                continue  # a teaser: the page itself says more
            company = item.get("hiringOrganization")
            names = [item.get("title"), company.get("name") if isinstance(company, dict) else None]
            heading = " at ".join(unescape(n) for n in names if isinstance(n, str) and n)
            return f"{heading}\n\n{text}"
    return None


class HTMLTextParser:
    """Turns an HTML page into text, then cleans it like ``PlainTextParser``. Plain text
    passes straight through, so saved .txt postings still work.

    A page that carries its posting as data (see ``_job_data``) gives exactly that. Any other
    page gives all its visible text.

    It keeps every bit of text, including text a page hides with CSS: a classic place to
    plant prompt injections, and menus and footers end up in the text too. Improvement
    ideas: drop hidden elements, or use a main-content extractor such as trafilatura.
    """

    def __init__(self) -> None:
        self.plain = PlainTextParser()

    def parse(self, doc: Document) -> Document:
        if _LOOKS_LIKE_HTML.search(doc.text[:5000]):
            page = _read_html(doc.text)
            doc = doc.model_copy(update={"text": _job_data(page.data_blocks) or page.text()})
        return self.plain.parse(doc)
