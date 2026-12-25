"""The contract for every pipeline stage.

Each stage is a small ``Protocol``: any class with the right method fits, no inheritance
needed. The skeleton ships the simplest implementation of each one, the baseline the
simplest real one. Every improvement is a new class placed next to the old ones and
registered by name in ``applypilot.components``, so you can swap one stage at a time and
let the evals tell you whether it helped.
"""

from typing import Protocol

from applypilot.schemas import (
    ApplicationCreate,
    ApplicationRecord,
    ApplicationStatus,
    Chunk,
    Document,
    Draft,
    Evidence,
    MatchReport,
    Requirement,
    RunResult,
    SaveReceipt,
    Stage,
)


class Fetcher(Protocol):
    """Source (a URL or a saved file) -> raw posting."""

    def fetch(self, source: str) -> Document: ...


class Parser(Protocol):
    """Raw posting -> clean text."""

    def parse(self, doc: Document) -> Document: ...


class InjectionGuard(Protocol):
    """Prepares untrusted text before any model reads it (delimit, tag, filter, detect)."""

    def protect(self, doc: Document) -> Document: ...


class SkillExtractor(Protocol):
    """Posting text -> the skills it asks for."""

    def extract(self, posting: Document) -> list[Requirement]: ...


class Chunker(Protocol):
    """Profile document -> retrievable chunks."""

    def chunk(self, doc: Document) -> list[Chunk]: ...


class Embedder(Protocol):
    """Texts -> vectors of unit length, so a dot product is the cosine similarity."""

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class VectorStore(Protocol):
    """Keeps chunk vectors and finds the nearest ones."""

    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None: ...

    def search(self, vector: list[float], k: int) -> list[Evidence]: ...

    def __len__(self) -> int: ...


class Retriever(Protocol):
    """RAG over your profile: index once, then search by skill."""

    def index(self, docs: list[Document]) -> int: ...

    def search(self, query: str, k: int) -> list[Evidence]: ...


class Matcher(Protocol):
    """Skills + your evidence -> covered or gap, with the evidence behind each decision."""

    def match(self, requirements: list[Requirement], retriever: Retriever) -> MatchReport: ...


class Writer(Protocol):
    """Match report -> draft resume bullets and a short cover note."""

    def write(self, posting: Document, report: MatchReport) -> Draft: ...


class Approver(Protocol):
    """The human in the loop. Nothing is saved unless this returns True."""

    def approve(self, result: RunResult) -> bool: ...


class Tracker(Protocol):
    """Where approved applications are stored."""

    def save(
        self, application: ApplicationCreate, status: ApplicationStatus = "approved"
    ) -> SaveReceipt:
        """Store it once: saving the exact same application again adds nothing."""
        ...

    def recent(self, limit: int = 50) -> list[ApplicationRecord]: ...

    def get(self, application_id: int) -> ApplicationRecord | None: ...

    def latest_for(self, posting_source: str) -> ApplicationRecord | None:
        """The newest application saved for this posting, if there is one."""
        ...

    def set_stage(self, application_id: int, stage: Stage) -> ApplicationRecord | None:
        """Note how far it has come. None if there is no such application."""
        ...

    def delete(self, application_id: int) -> bool:
        """False if there was no such application."""
        ...


class Orchestrator(Protocol):
    """Decides the order stages run in: a fixed pipeline now, agents later."""

    def run(self, source: str, approver: Approver | None = None) -> RunResult: ...
