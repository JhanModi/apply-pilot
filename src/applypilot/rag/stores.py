"""Vector stores keep chunk vectors and find the nearest ones."""

from applypilot.schemas import Chunk, Evidence


class InMemoryVectorStore:
    """Brute-force search over a Python list, rebuilt on every start.

    Plenty for a resume and a few project notes, so the baseline keeps it. Improvement idea,
    once you have many documents: Chroma or LanceDB, free and stored in a local folder, so
    the index survives restarts and you don't re-embed everything on each start.
    """

    def __init__(self) -> None:
        self._items: list[tuple[Chunk, list[float]]] = []

    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        self._items.extend(zip(chunks, vectors, strict=True))

    def search(self, vector: list[float], k: int) -> list[Evidence]:
        scored = [
            Evidence(chunk=chunk, score=sum(a * b for a, b in zip(vector, vec, strict=True)))
            for chunk, vec in self._items
        ]
        scored.sort(key=lambda e: e.score, reverse=True)
        return scored[:k]

    def __len__(self) -> int:
        return len(self._items)
