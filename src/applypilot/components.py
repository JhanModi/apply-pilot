"""Composition root: turns the names in ``Settings.components`` into objects.

To try a new implementation of a stage:
  1. write a class that satisfies the Protocol in ``interfaces.py``
  2. add one line to the matching table below
  3. select it in an experiment file (``configs/experiments/*.toml``)
  4. run the evals and compare against the previous row
"""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from applypilot.config import Settings
from applypilot.extraction.extractors import KeywordExtractor, LLMExtractor, PieceExtractor
from applypilot.ingest.fetchers import FileFetcher, WebFetcher
from applypilot.ingest.parsers import HTMLTextParser, PlainTextParser
from applypilot.interfaces import (
    Chunker,
    Embedder,
    Fetcher,
    InjectionGuard,
    Matcher,
    Parser,
    Retriever,
    SkillExtractor,
    Tracker,
    VectorStore,
    Writer,
)
from applypilot.llm import LLMClient, build_llm
from applypilot.matching.matchers import (
    CitedLLMJudgeMatcher,
    LexicalMatcher,
    LLMJudgeMatcher,
    SemanticMatcher,
)
from applypilot.rag.chunkers import FixedSizeChunker, WholeDocumentChunker
from applypilot.rag.embedders import HashingEmbedder, OpenAICompatEmbedder
from applypilot.rag.profile import is_example, load_profile
from applypilot.rag.retriever import HybridRetriever, ProfileRetriever
from applypilot.rag.stores import InMemoryVectorStore
from applypilot.security.guards import HeuristicGuard, LLMGuard, NoGuard
from applypilot.tracker.sqlite import SQLiteTracker
from applypilot.writing.writers import (
    LLMWriter,
    QuarantinedLLMWriter,
    ShortIdLLMWriter,
    TemplateWriter,
)

logger = logging.getLogger(__name__)


class Deps:
    """What a factory can use: the settings, plus one shared LLM client, built on first use
    (so the skeleton, which never asks for it, runs without Ollama)."""

    def __init__(self, settings: Settings, llm: LLMClient | None = None) -> None:
        self.settings = settings
        self._llm = llm

    @property
    def llm(self) -> LLMClient:
        if self._llm is None:
            self._llm = build_llm(self.settings.llm)
        return self._llm


# name -> factory. In each table the first entry is the skeleton's and the second the
# baseline's; later ones are improvements.
FETCHERS: dict[str, Callable[[Deps], Fetcher]] = {
    "file": lambda d: FileFetcher(root=d.settings.data_dir),
    "web": lambda d: WebFetcher(root=d.settings.data_dir),
}
PARSERS: dict[str, Callable[[Deps], Parser]] = {
    "plain": lambda d: PlainTextParser(),
    "html": lambda d: HTMLTextParser(),
}
GUARDS: dict[str, Callable[[Deps], InjectionGuard]] = {
    "none": lambda d: NoGuard(),
    "heuristic": lambda d: HeuristicGuard(),
    "llm": lambda d: LLMGuard(d.llm),
}
EXTRACTORS: dict[str, Callable[[Deps], SkillExtractor]] = {
    "keyword": lambda d: KeywordExtractor(),
    "llm": lambda d: LLMExtractor(d.llm),
    "llm_pieces": lambda d: PieceExtractor(d.llm),
}
CHUNKERS: dict[str, Callable[[Deps], Chunker]] = {
    "whole_doc": lambda d: WholeDocumentChunker(),
    "fixed": lambda d: FixedSizeChunker(
        size=d.settings.components.chunk_size, overlap=d.settings.components.chunk_overlap
    ),
}
EMBEDDERS: dict[str, Callable[[Deps], Embedder]] = {
    "hashing": lambda d: HashingEmbedder(),
    "openai_compat": lambda d: OpenAICompatEmbedder(d.settings.embedding),
}
STORES: dict[str, Callable[[Deps], VectorStore]] = {
    "memory": lambda d: InMemoryVectorStore(),
}
RETRIEVERS: dict[str, Callable[[Deps], ProfileRetriever]] = {
    "semantic": lambda d: _retriever(ProfileRetriever, d),
    "hybrid": lambda d: _retriever(HybridRetriever, d),
}
MATCHERS: dict[str, Callable[[Deps], Matcher]] = {
    "lexical": lambda d: LexicalMatcher(top_k=d.settings.components.top_k),
    "semantic": lambda d: SemanticMatcher(
        top_k=d.settings.components.top_k, threshold=d.settings.components.match_threshold
    ),
    "llm_judge": lambda d: LLMJudgeMatcher(d.llm, top_k=d.settings.components.top_k),
    "llm_judge_cited": lambda d: CitedLLMJudgeMatcher(d.llm, top_k=d.settings.components.top_k),
}
WRITERS: dict[str, Callable[[Deps], Writer]] = {
    "template": lambda d: TemplateWriter(),
    "llm": lambda d: LLMWriter(d.llm),
    "llm_short_ids": lambda d: ShortIdLLMWriter(d.llm),
    "llm_quarantined": lambda d: QuarantinedLLMWriter(d.llm),
}


@dataclass(frozen=True)
class PostingStages:
    """The stages that read a posting. On their own they never touch your profile."""

    fetcher: Fetcher
    parser: Parser
    guard: InjectionGuard


@dataclass(frozen=True)
class Components(PostingStages):
    settings: Settings
    deps: Deps
    extractor: SkillExtractor
    retriever: Retriever
    matcher: Matcher
    writer: Writer
    tracker: Tracker
    example_profile: bool = False  # the made-up resume is in use, not yours

    @property
    def llm(self) -> LLMClient:
        """The shared LLM client, for orchestrators that talk to the model themselves."""
        return self.deps.llm


def _pick[T](table: Mapping[str, Callable[[Deps], T]], stage: str, deps: Deps) -> T:
    name = getattr(deps.settings.components, stage)
    try:
        factory = table[name]
    except KeyError:
        options = ", ".join(sorted(table))
        raise ValueError(f"Unknown {stage} {name!r}. Options: {options}") from None
    return factory(deps)


def _retriever(kind: type[ProfileRetriever], deps: Deps) -> ProfileRetriever:
    return kind(
        chunker=_pick(CHUNKERS, "chunker", deps),
        embedder=_pick(EMBEDDERS, "embedder", deps),
        store=_pick(STORES, "store", deps),
        query_prefix=deps.settings.embedding.query_prefix,
        document_prefix=deps.settings.embedding.document_prefix,
    )


def build_posting_stages(settings: Settings, llm: LLMClient | None = None) -> PostingStages:
    """Only fetch, parse and guard, for the MCP server: no profile is loaded."""
    return _posting_stages(Deps(settings, llm))


def _posting_stages(deps: Deps) -> PostingStages:
    return PostingStages(
        fetcher=_pick(FETCHERS, "fetcher", deps),
        parser=_pick(PARSERS, "parser", deps),
        guard=_pick(GUARDS, "guard", deps),
    )


def build_components(settings: Settings, llm: LLMClient | None = None) -> Components:
    """Build every stage. Pass ``llm`` to use your own client (tests pass a FakeLLM)."""
    deps = Deps(settings, llm)
    retriever = _pick(RETRIEVERS, "retriever", deps)
    profile = load_profile(settings.profile_dir)
    chunks = retriever.index(profile)
    logger.info("Indexed %d profile chunk(s) from %s", chunks, settings.profile_dir)
    posting = _posting_stages(deps)
    return Components(
        settings=settings,
        deps=deps,
        fetcher=posting.fetcher,
        parser=posting.parser,
        guard=posting.guard,
        extractor=_pick(EXTRACTORS, "extractor", deps),
        retriever=retriever,
        matcher=_pick(MATCHERS, "matcher", deps),
        writer=_pick(WRITERS, "writer", deps),
        tracker=SQLiteTracker(settings.db_path),
        example_profile=is_example(profile),
    )
