"""Chunkers split a profile document into retrievable pieces."""

import re

from applypilot.schemas import Chunk, Document

_WORD = re.compile(r"\S+")


class WholeDocumentChunker:
    """One chunk per file. Fine for a one-page resume; one big chunk matches everything a
    little once you add long project notes."""

    def chunk(self, doc: Document) -> list[Chunk]:
        return [Chunk(id=f"{doc.source}#0", source=doc.source, text=doc.text)]


class FixedSizeChunker:
    """Windows of ``size`` words; neighbours share ``overlap`` words so a sentence cut at a
    border still appears whole in one of them. Line breaks inside a window are kept.

    The standard first chunker. It ignores structure, so one chunk can hold the end of one
    project and the start of the next. Improvement idea: split on Markdown headings and
    bullets, so each chunk is one project or one experience.
    """

    def __init__(self, size: int = 80, overlap: int = 20) -> None:
        if not 0 <= overlap < size:
            raise ValueError(f"Need 0 <= overlap < size, got size={size}, overlap={overlap}")
        self.size = size
        self.overlap = overlap

    def chunk(self, doc: Document) -> list[Chunk]:
        words = list(_WORD.finditer(doc.text))
        chunks: list[Chunk] = []
        start = 0
        while start < len(words):
            window = words[start : start + self.size]
            text = doc.text[window[0].start() : window[-1].end()]
            chunks.append(Chunk(id=f"{doc.source}#{len(chunks)}", source=doc.source, text=text))
            if start + self.size >= len(words):
                break
            start += self.size - self.overlap
        return chunks
