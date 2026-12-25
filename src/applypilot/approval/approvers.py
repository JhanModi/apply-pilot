"""Approvers decide whether a draft gets saved."""

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Confirm

from applypilot.schemas import RunResult, SkillMatch


class AutoApprover:
    """A fixed answer, for tests and evals where nobody is at the keyboard."""

    def __init__(self, decision: bool) -> None:
        self.decision = decision

    def approve(self, result: RunResult) -> bool:
        return self.decision


class ConsoleApprover:
    """Shows the draft in the terminal and asks before anything is saved."""

    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console()

    def approve(self, result: RunResult) -> bool:
        render_result(self.console, result)
        try:
            return Confirm.ask("Save this application to the tracker?", console=self.console)
        except EOFError:  # nobody is at the keyboard, e.g. in a script: that isn't a yes
            self.console.print()
            return False


def _skill_line(match: SkillMatch) -> str:
    label = "[green]has[/]  " if match.covered else "[yellow]gap[/]  "
    why = match.reason or ""
    if match.indirect_quote:  # the model's word isn't enough here, so show what it relied on
        label, why = "[yellow]has?[/] ", f'not named, only: "{match.indirect_quote}"'
    return f"{label} [bold]{escape(match.requirement.skill)}[/]: {escape(why)}"


def render_result(console: Console, result: RunResult) -> None:
    draft, report = result.draft, result.report
    if result.warnings:
        warnings = "\n".join(f"- {escape(w)}" for w in result.warnings)
        console.print(Panel(warnings, title="Check first", border_style="yellow"))
    # escape(): text from a posting or a model must never be read as rich markup.
    if any(m.reason for m in report.matches):
        # A judging matcher explains each call, so you can check it before approving.
        console.print(Panel("\n".join(map(_skill_line, report.matches)), title="Skills"))
    else:
        covered = escape(", ".join(report.covered_skills()) or "none")
        gaps = escape(", ".join(report.gap_skills()) or "none")
        console.print(
            Panel(f"[green]Covered:[/] {covered}\n[yellow]Gaps:[/] {gaps}", title="Skills")
        )
    bullets = "\n".join(f"- {escape(b.text)}" for b in draft.bullets) or "(no bullets)"
    console.print(Panel(bullets, title="Draft resume bullets"))
    console.print(Panel(escape(draft.cover_note), title="Draft cover note"))
