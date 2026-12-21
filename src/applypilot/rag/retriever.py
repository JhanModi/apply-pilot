"""The retriever composes the three swappable RAG parts: chunker -> embedder -> store."""

from applypilot.interfaces import Chunker, Embedder, VectorStore
from applypilot.schemas import Document, Evidence


class ProfileRetriever:
    def __init__(self, chunker: Chunker, embedder: Embedder, store: VectorStore) -> None:
        self.chunker = chunker
        self.embedder = embedder
        self.store = store

    def index(self, docs: list[Document]) -> int:
        """Chunk, embed and store the documents. Returns the number of chunks added."""
        chunks = [chunk for doc in docs for chunk in self.chunker.chunk(doc)]
        if chunks:
            self.store.add(chunks, self.embedder.embed([c.text for c in chunks]))
        return len(chunks)

    def search(self, query: str, k: int) -> list[Evidence]:
        if len(self.store) == 0:
            return []
        [vector] = self.embedder.embed([query])
        return self.store.search(vector, k)
