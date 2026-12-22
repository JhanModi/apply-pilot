"""Approvers decide whether a draft gets saved."""

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Confirm

from applypilot.schemas import Draft, MatchReport


class AutoApprover:
    """A fixed answer, for tests and evals where nobody is at the keyboard."""

    def __init__(self, decision: bool) -> None:
        self.decision = decision

    def approve(self, draft: Draft, report: MatchReport) -> bool:
        return self.decision


class ConsoleApprover:
    """Shows the draft in the terminal and asks before anything is saved."""

    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console()

    def approve(self, draft: Draft, report: MatchReport) -> bool:
        render_draft(self.console, draft, report)
        return Confirm.ask("Save this application to the tracker?", console=self.console)


def render_draft(console: Console, draft: Draft, report: MatchReport) -> None:
    # escape(): text from a posting or a model must never be read as rich markup.
    if any(m.reason for m in report.matches):
        # A judging matcher explains each call, so you can check it before approving.
        lines = [
            f"{'[green]has[/]  ' if m.covered else '[yellow]gap[/]  '} "
            f"[bold]{escape(m.requirement.skill)}[/]: {escape(m.reason or '')}"
            for m in report.matches
        ]
        console.print(Panel("\n".join(lines), title="Skills"))
    else:
        covered = escape(", ".join(report.covered_skills()) or "none")
        gaps = escape(", ".join(report.gap_skills()) or "none")
        console.print(
            Panel(f"[green]Covered:[/] {covered}\n[yellow]Gaps:[/] {gaps}", title="Skills")
        )
    bullets = "\n".join(f"- {escape(b.text)}" for b in draft.bullets) or "(no bullets)"
    console.print(Panel(bullets, title="Draft resume bullets"))
    console.print(Panel(escape(draft.cover_note), title="Draft cover note"))
