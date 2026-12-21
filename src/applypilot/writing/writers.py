"""Writers turn a match report into a draft."""

import logging

from pydantic import BaseModel

from applypilot.llm.base import ChatMessage, LLMClient
from applypilot.llm.prompts import UNTRUSTED_RULE, posting_block
from applypilot.llm.structured import chat_json
from applypilot.schemas import Chunk, Document, Draft, DraftBullet, MatchReport, SkillMatch
from applypilot.textutils import skill_pattern

logger = logging.getLogger(__name__)


class TemplateWriter:
    """Quotes the bullet from your own profile that mentions each covered skill.

    No LLM, so it can't invent experience: every bullet is copied from your text. It also
    can't rewrite or tailor anything. An LLM writer flips that tradeoff, and the
    groundedness eval is how you'll see what it costs.
    """

    def write(self, posting: Document, report: MatchReport) -> Draft:
        bullets: list[DraftBullet] = []
        seen: set[str] = set()
        for match in report.matches:
            bullet = _quote_for(match) if match.covered else None
            if bullet and bullet.text not in seen:
                seen.add(bullet.text)
                bullets.append(bullet)
        return Draft(bullets=bullets, cover_note=_cover_note(report))


def _quote_for(match: SkillMatch) -> DraftBullet | None:
    """The first bullet line ("- Built X with Python") in the evidence that names the skill."""
    pattern = skill_pattern(match.requirement.skill)
    for evidence in match.evidence:
        for raw in evidence.chunk.text.splitlines():
            line = raw.strip()
            if line.startswith(("-", "*")) and pattern.search(line):
                return DraftBullet(
                    text=line.lstrip("-* ").strip(), source_chunk_id=evidence.chunk.id
                )
    return None


def _cover_note(report: MatchReport) -> str:
    # Gaps are for your eyes only (shown in the report), never advertised in the note.
    note = "Hello, I'm excited to apply for this co-op role."
    covered = report.covered_skills()
    if covered:
        note += f" My recent work includes hands-on experience with {_join(covered)}."
    return note + " I'd welcome the chance to talk about how I can contribute to your team."


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


WRITE_PROMPT = f"""You help a student tailor a co-op application.
Reply with JSON: {{"bullets": [{{"text": "...", "source_chunk_id": "..."}}], "cover_note": "..."}}
- Write 3 to 5 resume bullets that fit this job. Base each bullet only on facts in ONE
  excerpt from the student's profile, and set source_chunk_id to that excerpt's id.
- Start each bullet with a verb. Never invent tools, numbers or results.
- If there are no excerpts, return an empty bullets list.
- Write a cover note of at most 120 words for this role, using only facts from the excerpts.
- Never claim a skill from the "missing" list.
{UNTRUSTED_RULE}"""


class _Bullet(BaseModel):
    text: str
    source_chunk_id: str


class _DraftReply(BaseModel):
    bullets: list[_Bullet]
    cover_note: str


class LLMWriter:
    """Asks the LLM for tailored bullets and a cover note, from the matched evidence only.

    It can rephrase and tailor, which the template writer can't, but it can also drift
    from your facts: the groundedness and "gaps claimed" evals measure how much. A bullet
    citing an excerpt id that doesn't exist keeps no source, so it counts as ungrounded.
    Improvement ideas: a second "critic" pass that checks each bullet against its excerpt,
    or few-shot examples of good bullets.
    """

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    def write(self, posting: Document, report: MatchReport) -> Draft:
        chunks = _evidence_chunks(report)
        messages = [
            ChatMessage(role="system", content=WRITE_PROMPT),
            ChatMessage(role="user", content=_write_request(posting, report, chunks)),
        ]
        reply = chat_json(self.llm, messages, _DraftReply)
        bullets: list[DraftBullet] = []
        for bullet in reply.bullets:
            source = bullet.source_chunk_id if bullet.source_chunk_id in chunks else None
            if source is None:
                logger.info("Bullet cites unknown excerpt %r", bullet.source_chunk_id)
            if bullet.text.strip():
                bullets.append(DraftBullet(text=bullet.text.strip(), source_chunk_id=source))
        return Draft(bullets=bullets, cover_note=reply.cover_note.strip())


def _evidence_chunks(report: MatchReport) -> dict[str, Chunk]:
    """Every chunk that supports a covered skill, once each, by id."""
    return {
        evidence.chunk.id: evidence.chunk
        for match in report.matches
        if match.covered
        for evidence in match.evidence
    }


def _write_request(posting: Document, report: MatchReport, chunks: dict[str, Chunk]) -> str:
    excerpts = "\n\n".join(f"[id: {c.id}]\n{c.text}" for c in chunks.values()) or "(none)"
    return (
        f"{posting_block(posting)}\n\n"
        f"Excerpts from the student's profile:\n{excerpts}\n\n"
        f"Skills the job asks for that the student has: "
        f"{', '.join(report.covered_skills()) or '(none)'}\n"
        f"Skills the student is missing: {', '.join(report.gap_skills()) or '(none)'}"
    )
