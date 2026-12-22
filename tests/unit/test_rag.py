import json
import math

import httpx
import pytest

from applypilot.config import EmbeddingSettings
from applypilot.rag.chunkers import FixedSizeChunker, WholeDocumentChunker
from applypilot.rag.embedders import HashingEmbedder, OpenAICompatEmbedder
from applypilot.rag.retriever import ProfileRetriever
from applypilot.rag.stores import InMemoryVectorStore
from applypilot.schemas import Document


def make_retriever() -> ProfileRetriever:
    return ProfileRetriever(WholeDocumentChunker(), HashingEmbedder(), InMemoryVectorStore())


def test_hashing_embedder_is_deterministic_and_unit_length() -> None:
    first, second = HashingEmbedder(dim=64).embed(["python sql", "python sql"])
    assert first == second
    assert math.isclose(sum(v * v for v in first), 1.0)


def test_retriever_ranks_the_relevant_chunk_first() -> None:
    retriever = make_retriever()
    retriever.index(
        [
            Document(source="a.md", text="Built dashboards in Tableau", trust="trusted"),
            Document(source="b.md", text="Trained PyTorch models for vision", trust="trusted"),
        ]
    )
    top, *_ = retriever.search("pytorch", k=2)
    assert top.chunk.source == "b.md"


def test_search_on_an_empty_index_returns_nothing() -> None:
    assert make_retriever().search("python", k=3) == []


def test_fixed_chunker_windows_overlap_and_keep_line_breaks() -> None:
    doc = Document(source="r.md", text="one two three\nfour five six seven", trust="trusted")
    chunks = FixedSizeChunker(size=4, overlap=1).chunk(doc)
    assert [c.text for c in chunks] == ["one two three\nfour", "four five six seven"]
    assert [c.id for c in chunks] == ["r.md#0", "r.md#1"]


def test_fixed_chunker_edge_cases() -> None:
    assert FixedSizeChunker().chunk(Document(source="e.md", text="   ")) == []
    assert len(FixedSizeChunker(size=10, overlap=2).chunk(Document(source="s", text="a b"))) == 1
    with pytest.raises(ValueError):
        FixedSizeChunker(size=5, overlap=5)


def test_api_embedder_batches_keeps_order_and_normalizes() -> None:
    requests: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        data = [{"index": i, "embedding": [3.0, 4.0]} for i in range(len(body["input"]))]
        return httpx.Response(200, json={"data": list(reversed(data))})

    embedder = OpenAICompatEmbedder(
        EmbeddingSettings(model="nomic-embed-text"),
        batch_size=2,
        transport=httpx.MockTransport(handler),
    )
    vectors = embedder.embed(["a", "b", "c"])
    assert [r["input"] for r in requests] == [["a", "b"], ["c"]]
    assert requests[0]["model"] == "nomic-embed-text"
    assert vectors == [[0.6, 0.8]] * 3


def test_retriever_adds_the_query_and_document_prefixes() -> None:
    seen: list[str] = []

    class Recorder(HashingEmbedder):
        def embed(self, texts: list[str]) -> list[list[float]]:
            seen.extend(texts)
            return super().embed(texts)

    retriever = ProfileRetriever(
        WholeDocumentChunker(), Recorder(), InMemoryVectorStore(), "q: ", "d: "
    )
    retriever.index([Document(source="a.md", text="Python", trust="trusted")])
    retriever.search("SQL", k=1)
    assert seen == ["d: Python", "q: SQL"]
