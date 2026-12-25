"""The retriever composes the three swappable RAG parts: chunker -> embedder -> store."""

from applypilot.interfaces import Chunker, Embedder, VectorStore
from applypilot.schemas import Document, Evidence
from applypilot.textutils import names_skill


class ProfileRetriever:
    def __init__(
        self,
        chunker: Chunker,
        embedder: Embedder,
        store: VectorStore,
        query_prefix: str = "",
        document_prefix: str = "",
    ) -> None:
        self.chunker = chunker
        self.embedder = embedder
        self.store = store
        # Markers some embedding models expect, so a short question and a long passage
        # land near each other (see EmbeddingSettings).
        self.query_prefix = query_prefix
        self.document_prefix = document_prefix

    def index(self, docs: list[Document]) -> int:
        """Chunk, embed and store the documents. Returns the number of chunks added."""
        chunks = [chunk for doc in docs for chunk in self.chunker.chunk(doc)]
        if chunks:
            texts = [self.document_prefix + c.text for c in chunks]
            self.store.add(chunks, self.embedder.embed(texts))
        return len(chunks)

    def search(self, query: str, k: int) -> list[Evidence]:
        if len(self.store) == 0:
            return []
        [vector] = self.embedder.embed([self.query_prefix + query])
        return self.store.search(vector, k)


class HybridRetriever(ProfileRetriever):
    """Excerpts that contain the query word for word come first, then the nearest in meaning.

    Embeddings are weak on short exact names: asked for "C++", they ranked project stories
    above the skills list that says C++. Word search has no such problem, but only finds
    exact names, so each covers for the other.
    """

    def search(self, query: str, k: int) -> list[Evidence]:
        ranked = super().search(query, len(self.store))
        named = [hit for hit in ranked if names_skill(hit.chunk.text, query)]
        return [*named, *(hit for hit in ranked if hit not in named)][:k]
