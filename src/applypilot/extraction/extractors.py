"""Skill extractors: posting text -> list of required skills."""

import logging
import re
from collections.abc import Iterable

from pydantic import BaseModel

from applypilot.llm.base import ChatMessage, LLMClient
from applypilot.llm.prompts import UNTRUSTED_RULE, posting_block
from applypilot.llm.structured import chat_json
from applypilot.schemas import Document, Requirement
from applypilot.textutils import line_at, skill_pattern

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
    skills: list[_ExtractedSkill]


class LLMExtractor:
    """Asks the LLM for the skills, as JSON, each with the posting words it came from.

    Then a cheap grounding check: a skill is kept only if its quote (or its name) really
    appears in the posting, so skills the model made up are dropped. Sees skills outside any
    list and reads context ("you'll excel here" is not Excel), but its names vary from run
    to run ("REST APIs" vs "RESTful services") and it costs a model call.
    """

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    def extract(self, posting: Document) -> list[Requirement]:
        messages = [
            ChatMessage(role="system", content=EXTRACT_PROMPT),
            ChatMessage(role="user", content=posting_block(posting)),
        ]
        reply = chat_json(self.llm, messages, _Extraction)
        found: list[Requirement] = []
        seen: set[str] = set()
        for item in reply.skills:
            name = " ".join(item.skill.split())
            if not name or name.lower() in seen:
                continue
            quote = _locate(posting.text, item.quote, name)
            if quote is None:
                logger.info("Dropped %r: neither it nor its quote is in the posting", name)
                continue
            seen.add(name.lower())
            found.append(Requirement(skill=name, quote=quote))
        return found


def _locate(text: str, *needles: str) -> str | None:
    """The posting line holding the first needle found (whitespace and case ignored)."""
    for needle in needles:
        words = needle.split()
        if not words:
            continue
        match = re.search(r"\s+".join(map(re.escape, words)), text, re.IGNORECASE)
        if match:
            return line_at(text, match.start())
    return None
