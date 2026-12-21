"""Parsers turn a raw posting into clean text."""

import re
from html.parser import HTMLParser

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
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP:
            self._skip_depth += 1
        elif tag in _BLOCK:
            self.parts.append("\n- " if tag == "li" else "\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self.parts.append(data)


class HTMLTextParser:
    """Keeps the visible text of an HTML page, then cleans it like ``PlainTextParser``.
    Plain text passes straight through, so saved .txt postings still work.

    It keeps every bit of text, including text a page hides with CSS: a classic place to
    plant prompt injections, and menus and footers end up in the text too. Improvement
    ideas: drop hidden elements, or use a main-content extractor such as trafilatura.
    """

    def __init__(self) -> None:
        self.plain = PlainTextParser()

    def parse(self, doc: Document) -> Document:
        if _LOOKS_LIKE_HTML.search(doc.text[:5000]):
            collector = _TextCollector()
            collector.feed(doc.text)
            collector.close()
            lines = (" ".join(line.split()) for line in "".join(collector.parts).split("\n"))
            doc = doc.model_copy(update={"text": "\n".join(lines)})
        return self.plain.parse(doc)
