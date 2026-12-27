"""One agent, one conversation: the model reads the posting and picks the next step itself.

It has two tools. ``check_skill`` runs the same matcher as the pipeline, so the comparison
is about who drives, not about who judges skills better. ``write_draft`` ends the run.
The rules that must hold live inside the tools, not in the prompt: a checked skill has to be
in the posting, a bullet has to cite an excerpt the agent was really shown.

What it can't do matters as much. It has no fetch tool (a posting could talk it into sending
your resume out in a URL) and no save tool (that needs your yes).
"""

from pydantic import BaseModel, Field

from applypilot.components import Components
from applypilot.errors import ContextLengthError, LLMOutputError
from applypilot.interfaces import Approver
from applypilot.llm.base import ChatMessage
from applypilot.llm.budget import token_limit
from applypilot.llm.prompts import UNTRUSTED_RULE, posting_block
from applypilot.observability.tracing import Tracer
from applypilot.orchestration.agent_loop import Tool, ToolError, run_agent_loop
from applypilot.orchestration.steps import load_posting, review_and_save
from applypilot.schemas import (
    Chunk,
    Document,
    Draft,
    DraftBullet,
    MatchReport,
    Requirement,
    RunResult,
    SkillMatch,
)
from applypilot.textutils import locate

AGENT_PROMPT = f"""You help a student apply for a co-op job. Work only through tool calls.
1. Call check_skill once for every skill the posting asks for: languages, frameworks, tools,
   platforms, methods and soft skills. Leave out degrees, years of experience, benefits and
   facts about the company. You can make several calls at once.
2. When every skill is checked, call write_draft once:
   - 3 to 5 resume bullets that fit this job. Base each bullet only on facts in ONE excerpt
     that check_skill showed you, and set excerpt_id to that excerpt's id.
   - Start each bullet with a verb. Never invent tools, numbers or results.
   - A cover note of at most 120 words for this role, using only facts from the excerpts.
   - Never claim a skill that check_skill said is missing.
{UNTRUSTED_RULE}"""


class CheckSkillArgs(BaseModel):
    skill: str = Field(description='A short, standard name of 1 to 4 words, e.g. "Python".')
    quote: str = Field(description="The exact words from the posting that mention the skill.")


class BulletArgs(BaseModel):
    text: str = Field(description="The resume bullet.")
    excerpt_id: str = Field(description='The excerpt it is based on, e.g. "E1".')


class WriteDraftArgs(BaseModel):
    bullets: list[BulletArgs]
    cover_note: str


class _Workspace:
    """What the agent has found so far in one run, and the tools that change it."""

    def __init__(self, components: Components, posting: Document, coverage_check: bool) -> None:
        self.c = components
        self.posting = posting
        self.coverage_check = coverage_check  # turned off again once it has been used
        self.matches: dict[str, SkillMatch] = {}  # by lower-case skill name
        self.excerpts: dict[str, Chunk] = {}  # "E1" -> chunk, in the order they were shown
        self.draft = Draft()
        self.done = False

    def tools(self) -> list[Tool]:
        return [
            Tool(
                name="check_skill",
                description="Check one skill from the posting against the student's profile. "
                "Says whether the student has it and shows the profile excerpts that prove it.",
                args=CheckSkillArgs,
                run=self.check_skill,
            ),
            Tool(
                name="write_draft",
                description="Hand in the finished resume bullets and cover note. Ends the task.",
                args=WriteDraftArgs,
                run=self.write_draft,
            ),
        ]

    def check_skill(self, args: CheckSkillArgs) -> str:
        name = " ".join(args.skill.split())
        if not name:
            raise ToolError("skill is empty.")
        if name.lower() in self.matches:
            return f"{name} was already checked."
        quote = locate(self.posting.text, args.quote, name)
        if quote is None:
            raise ToolError(f"{name!r} is not in the posting. Check only skills it asks for.")
        requirement = Requirement(skill=name, quote=quote)
        try:
            match = self.c.matcher.match([requirement], self.c.retriever).matches[0]
        except (LLMOutputError, ContextLengthError) as exc:
            raise ToolError(f"The check of {name!r} failed. Try it once more.") from exc
        self.matches[name.lower()] = match
        if not match.covered:
            return f"MISSING: {name}. Do not claim it."
        return "\n\n".join([f"HAS: {name}.", *(self._show(e.chunk) for e in match.evidence)])

    def _show(self, chunk: Chunk) -> str:
        """An excerpt with its short id; its text only the first time, to save tokens."""
        for eid, seen in self.excerpts.items():
            if seen.id == chunk.id:
                return f"[{eid}] (shown above)"
        eid = f"E{len(self.excerpts) + 1}"
        self.excerpts[eid] = chunk
        return f"[{eid}]\n{chunk.text}"

    def _skipped_lines(self) -> list[str]:
        """The posting's list items that no checked skill was quoted from."""
        quoted = {m.requirement.quote for m in self.matches.values()}
        lines = (line.strip() for line in self.posting.text.splitlines())
        return [line for line in lines if line.startswith(("-", "*", "•")) and line not in quoted]

    def write_draft(self, args: WriteDraftArgs) -> str:
        if not self.matches:
            raise ToolError("Check the posting's skills with check_skill first.")
        skipped = self._skipped_lines() if self.coverage_check else []
        self.coverage_check = False
        if skipped:
            lines = posting_block(self.posting.model_copy(update={"text": "\n".join(skipped)}))
            raise ToolError(
                "Not yet: you checked no skill from these posting lines. Call check_skill for "
                f"each skill they ask for, then call write_draft again.\n{lines}"
            )
        bullets = [b for b in args.bullets if b.text.strip()]
        # Kept even if refused below, so a run that hits the step limit still has a draft.
        self.draft = Draft(
            bullets=[
                DraftBullet(
                    text=b.text.strip(),
                    source_chunk_id=self.excerpts[b.excerpt_id].id
                    if b.excerpt_id in self.excerpts
                    else None,
                )
                for b in bullets
            ],
            cover_note=args.cover_note.strip(),
        )
        ids = ", ".join(self.excerpts)
        unknown = sorted({b.excerpt_id for b in bullets} - set(self.excerpts))
        if unknown:
            raise ToolError(f"Unknown excerpt ids {unknown}. You were shown: {ids or 'none'}.")
        if self.excerpts and not bullets:
            raise ToolError(f"Write 3 to 5 bullets from the excerpts you were shown: {ids}.")
        self.done = True
        return "Draft accepted."


class SingleAgentOrchestrator:
    """With ``coverage_check``, the first draft is sent back if the agent skipped lines of the
    posting. Small models tend to check a few skills and call it done; code can see what they
    skipped, so the environment tells them instead of the prompt begging them."""

    def __init__(self, components: Components, coverage_check: bool = False) -> None:
        self.c = components
        self.coverage_check = coverage_check

    def run(self, source: str, approver: Approver | None = None) -> RunResult:
        tracer = Tracer()
        with token_limit(self.c.settings.components.max_tokens):
            result = self._draft(tracer, source)
        return review_and_save(self.c, tracer, result, approver)

    def _draft(self, tracer: Tracer, source: str) -> RunResult:
        c = self.c
        posting = load_posting(c, tracer, source)
        work = _Workspace(c, posting, self.coverage_check)
        stop_reason = run_agent_loop(
            c.llm,
            [
                ChatMessage(role="system", content=AGENT_PROMPT),
                ChatMessage(role="user", content=posting_block(posting)),
            ],
            work.tools(),
            is_done=lambda: work.done,
            tracer=tracer,
            max_steps=c.settings.components.max_steps,
        )
        matches = list(work.matches.values())
        return RunResult(
            posting_source=source,
            title=posting.title,
            posting=posting.lines,
            requirements=[m.requirement for m in matches],
            report=MatchReport(matches=matches),
            draft=work.draft,
            status="pending_review",
            stop_reason=stop_reason,
            trace=tracer.spans,
        )
