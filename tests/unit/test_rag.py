import json
import math

import httpx
import pytest

from applypilot.config import EmbeddingSettings
from applypilot.rag.chunkers import FixedSizeChunker, WholeDocumentChunker
from applypilot.rag.embedders import HashingEmbedder, OpenAICompatEmbedder
from applypilot.rag.retriever import HybridRetriever, ProfileRetriever
from applypilot.rag.stores import InMemoryVectorStore
from applypilot.schemas import Document
from applypilot.textutils import names_skill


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


class SameDirection:
    """An embedder that ranks by the number in each text, whatever the question."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        scores = [next((int(w) for w in t.split() if w.isdigit()), 100) / 100 for t in texts]
        return [[s, math.sqrt(1 - s * s)] for s in scores]


def test_hybrid_search_puts_the_exact_name_first_then_the_nearest_in_meaning() -> None:
    texts = ["Robot arm 90", "Web shop 80", "Languages: C++, C 10", "Poster 20", "C++ club 30"]
    documents = [Document(source=t, text=t, trust="trusted") for t in texts]
    found = {}
    for kind in (ProfileRetriever, HybridRetriever):
        retriever = kind(WholeDocumentChunker(), SameDirection(), InMemoryVectorStore())
        retriever.index(documents)
        found[kind] = [hit.chunk.text for hit in retriever.search("C++", k=3)]
    assert found[ProfileRetriever] == ["Robot arm 90", "Web shop 80", "C++ club 30"]
    assert found[HybridRetriever] == ["C++ club 30", "Languages: C++, C 10", "Robot arm 90"]


def test_hybrid_search_on_an_empty_index_returns_nothing() -> None:
    empty = HybridRetriever(WholeDocumentChunker(), SameDirection(), InMemoryVectorStore())
    assert empty.search("C++", k=3) == []


@pytest.mark.parametrize(
    ("text", "skill", "named"),
    [
        ("Languages: Java, C++", "c++", True),
        ("Languages: JavaScript, C++", "Java", False),
        ("Languages: C++", "C", False),
        ("Built REST APIs", "REST API", True),
        ("Built a REST API", "rest apis", True),
        ("Object-Oriented Programming", "object oriented", True),
        ("Test driven development", "test-driven development", True),
        ("Rebuilt the front-end", "Frontend", True),
        ("Front end and back end work", "backend", True),
        ("Full-stack web app", "fullstack", True),
        ("A fullstack web app", "Full Stack", True),
        ("Sat in front ending the talk", "frontend", False),
        ("Won a g o game", "Go", False),
        ("Packaged it in Docker", "microservices", False),
        ("Java, C++", " ", False),
        ("Java, C++", "s", False),
    ],
)
def test_names_skill(text: str, skill: str, named: bool) -> None:
    assert names_skill(text, skill) is named
