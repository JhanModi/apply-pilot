"""Skill extractors: posting text -> list of required skills."""

import logging
from collections.abc import Iterable, Sequence
from typing import Literal

from pydantic import BaseModel

from applypilot.errors import ContextLengthError
from applypilot.llm.base import ChatMessage, LLMClient
from applypilot.llm.prompts import UNTRUSTED_RULE, posting_block
from applypilot.llm.structured import chat_json
from applypilot.schemas import Document, Requirement
from applypilot.textutils import line_at, locate, skill_pattern

logger = logging.getLogger(__name__)

# A small hand-picked list. Anything outside it is invisible to the keyword extractor; the
# eval's "missed" column shows exactly what that costs.
SKILL_VOCABULARY: tuple[str, ...] = (
    # languages
    "python", "java", "javascript", "typescript", "c++", "c#", "rust", "sql",
    # data and ML
    "pandas", "numpy", "scikit-learn", "pytorch", "tensorflow", "machine learning",
    "deep learning", "computer vision", "nlp", "llm", "rag", "statistics",
    "excel", "tableau", "power bi", "spark", "airflow",
    # backend and infra
    "fastapi", "flask", "django", "spring boot", "node.js", "react", "graphql",
    "rest api", "postgresql", "mysql", "mongodb", "docker", "kubernetes",
    "aws", "gcp", "azure", "linux", "git", "ci/cd", "mlops",
)  # fmt: skip


class KeywordExtractor:
    """Finds skills from a fixed vocabulary by whole-word matching. No LLM, no cost.

    Its limits are the point: it can't see skills outside the list, misses plurals and
    synonyms ("REST APIs", "ML"), and can't tell a skill from an ordinary word ("you'll
    excel here"). Keep it as the reference row once the LLM extractor exists.
    """

    def __init__(self, vocabulary: Iterable[str] = SKILL_VOCABULARY) -> None:
        self.vocabulary = tuple(vocabulary)

    def extract(self, posting: Document) -> list[Requirement]:
        found: list[Requirement] = []
        for skill in self.vocabulary:
            match = skill_pattern(skill).search(posting.text)
            if match:
                as_written = " ".join(match.group(0).split())  # keep the posting's spelling
                found.append(
                    Requirement(skill=as_written, quote=line_at(posting.text, match.start()))
                )
        return found


EXTRACT_PROMPT = f"""You read job postings and list the skills they ask for.
Reply with JSON: {{"skills": [{{"skill": "...", "quote": "..."}}]}}
- skill: a short, standard name of 1 to 4 words, e.g. "Python", "REST APIs", "communication".
- Include languages, frameworks, tools, platforms, methods and soft skills the job asks for.
- Leave out degrees, years of experience, benefits and facts about the company.
- quote: the exact words from the posting where the skill is mentioned.
- List each skill once.
{UNTRUSTED_RULE}"""


class _ExtractedSkill(BaseModel):
    skill: str
    quote: str


class _Extraction(BaseModel):
    skills: Sequence[_ExtractedSkill]


class LLMExtractor:
    """Asks the LLM for the skills, as JSON, each with the posting words it came from.

    Then a cheap grounding check: a skill is kept only if its quote (or its name) really
    appears in the posting, so skills the model made up are dropped. Sees skills outside any
    list and reads context ("you'll excel here" is not Excel), but its names vary from run
    to run ("REST APIs" vs "RESTful services") and it costs a model call.

    A page that doesn't fit in the model's window is cut in half and each half is read on
    its own, again if needed. Nothing has to know how big the window is.
    """

    prompt = EXTRACT_PROMPT
    reply_shape: type[_Extraction] = _Extraction

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    def extract(self, posting: Document) -> list[Requirement]:
        found: list[Requirement] = []
        seen: set[str] = set()
        for item in self._read(posting):
            name = " ".join(item.skill.split())
            if not name or name.lower() in seen:
                continue
            quote = locate(posting.text, item.quote, name)
            if quote is None:
                logger.info("Dropped %r: neither it nor its quote is in the posting", name)
                continue
            seen.add(name.lower())
            found.append(Requirement(skill=name, quote=quote))
        return found

    def _read(self, posting: Document) -> list[_ExtractedSkill]:
        messages = [
            ChatMessage(role="system", content=self.prompt),
            ChatMessage(role="user", content=posting_block(posting)),
        ]
        try:
            return list(chat_json(self.llm, messages, self.reply_shape).skills)
        except ContextLengthError:
            lines = posting.text.split("\n")
            if len(lines) == 1:
                raise
            logger.info("%s doesn't fit: reading each half on its own", posting.source)
            middle = len(lines) // 2
            halves = ("\n".join(lines[:middle]), "\n".join(lines[middle:]))
            return [
                skill
                for half in halves
                if half.strip()
                for skill in self._read(posting.model_copy(update={"text": half}))
            ]


PIECE_PROMPT = f"""You read a part of a job posting and list the skills it asks for.
Reply with JSON: {{"skills": [{{"skill": "...", "quote": "...", "kind": "..."}}]}}
- skill: a short, standard name of 1 to 4 words, e.g. "Python", "REST APIs", "communication".
- Include languages, frameworks, tools, platforms, methods and soft skills the job asks for,
  also the ones that are only nice to have.
- When a line names several skills, list each one on its own: "Java, Go or C++" is three.
- Leave out degrees, years of experience, benefits, goals, tasks and facts about the company.
- quote: the exact words from the posting where the skill is mentioned.
- kind: "technology" (language, framework, tool, platform), "method", "knowledge" (a field you
  can study), "soft skill", "certification" (a certificate or license), or "other" (a task, a
  goal, a product part, a vague phrase).
- List each skill once. Many parts name no skills at all: then the list is empty.
{UNTRUSTED_RULE}"""


class _SortedSkill(_ExtractedSkill):
    kind: Literal["technology", "method", "knowledge", "soft skill", "certification", "other"]


class _SortedExtraction(_Extraction):
    skills: Sequence[_SortedSkill]


class PieceExtractor(LLMExtractor):
    """Reads the posting a few paragraphs at a time.

    Given a whole real posting, a small model lists about a dozen skills and stops, often
    halfway through the requirements. With less to read per question it finds far more. It
    also finds more things that aren't skills ("pride"), so it has to say what kind of thing
    each one is, and "other" is dropped.
    """

    prompt = PIECE_PROMPT
    reply_shape = _SortedExtraction

    def __init__(self, llm: LLMClient, piece_chars: int = 1500) -> None:
        super().__init__(llm)
        self.piece_chars = piece_chars

    def _read(self, posting: Document) -> list[_ExtractedSkill]:
        found: list[_ExtractedSkill] = []
        for piece in _pieces(posting.text, self.piece_chars):
            found += super()._read(posting.model_copy(update={"text": piece}))
        return [s for s in found if not (isinstance(s, _SortedSkill) and s.kind == "other")]


def _pieces(text: str, size: int) -> list[str]:
    """Whole lines, up to about ``size`` characters per piece. A text that is only a little
    longer stays in one piece: a short last one would lose its context."""
    if len(text) <= size * 1.3:
        return [text]
    pieces = [""]
    for line in text.split("\n"):
        if pieces[-1].strip() and len(pieces[-1]) + len(line) > size:
            pieces.append("")
        pieces[-1] += line + "\n"
    return [piece for piece in pieces if piece.strip()]
