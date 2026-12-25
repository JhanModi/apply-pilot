"""Command-line interface: ``uv run applypilot --help``."""

import platform
import time
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from applypilot import __version__
from applypilot.approval.approvers import AutoApprover, ConsoleApprover, render_result
from applypilot.components import build_components, build_posting_stages
from applypilot.config import Settings, get_settings, load_experiment
from applypilot.errors import ApplyPilotError, LLMError, ProfileError, TrackerError
from applypilot.interfaces import Approver
from applypilot.llm import build_llm
from applypilot.llm.base import ChatMessage
from applypilot.observability.log import setup_logging
from applypilot.orchestration import build_orchestrator
from applypilot.rag.embedders import OpenAICompatEmbedder
from applypilot.rag.profile import is_example, load_profile
from applypilot.schemas import RunResult
from applypilot.tracker.sqlite import SQLiteTracker

app = typer.Typer(
    help="ApplyPilot: tailor co-op applications, with you approving every save.",
    no_args_is_help=True,
)
console = Console()


@app.callback()
def main(
    ctx: typer.Context,
    config: Annotated[
        Path | None,
        typer.Option(
            "--config", "-c", help="Experiment file, e.g. configs/experiments/skeleton.toml"
        ),
    ] = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Debug logging.")] = False,
) -> None:
    settings = load_experiment(config) if config else get_settings()
    ctx.obj = settings
    setup_logging("DEBUG" if verbose else settings.log_level)


@app.command()
def run(
    ctx: typer.Context,
    source: Annotated[
        str,
        typer.Argument(
            help="A posting URL, or a saved file such as data/samples/postings/ml_engineer_coop.txt"
        ),
    ],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Save without asking.")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Show the draft, never save.")] = False,
) -> None:
    """Analyze one posting, show the draft, and save it if you approve."""
    settings: Settings = ctx.obj
    approver: Approver | None = None
    if not dry_run:
        approver = AutoApprover(True) if yes else ConsoleApprover(console)
    try:
        orchestrator = build_orchestrator(build_components(settings))
        result = orchestrator.run(source, approver=approver)
    except (ApplyPilotError, FileNotFoundError, PermissionError, ValueError) as exc:
        console.print(f"[red]Error:[/] {escape(str(exc))}")
        if isinstance(exc, LLMError):
            console.print("To check the models, run [bold]applypilot doctor[/].")
        raise typer.Exit(1) from exc

    # The console approver has already shown the draft, unless there was none to approve.
    if not isinstance(approver, ConsoleApprover) or result.draft.is_empty():
        render_result(console, result)
    _print_trace(result)
    saved = (
        f"This exact application was already saved as #{result.application_id}, so nothing was "
        "added."
        if result.already_saved
        else f"Saved as application #{result.application_id}."
    )
    messages = {
        "approved": f"[green]{saved}[/]",
        "rejected": "[yellow]Not saved.[/]",
        "pending_review": "Dry run: nothing saved.",
    }
    console.print(messages[result.status])


@app.command("list")
def list_applications(
    ctx: typer.Context,
    limit: Annotated[int, typer.Option(help="How many to show.")] = 20,
) -> None:
    """Show recently saved applications."""
    settings: Settings = ctx.obj
    try:
        records = SQLiteTracker(settings.db_path).recent(limit)
    except TrackerError as exc:
        console.print(f"[red]Error:[/] {escape(str(exc))}")
        raise typer.Exit(1) from exc
    if not records:
        console.print("No applications saved yet. Try: applypilot run <posting>")
        return
    table = Table("#", "Saved (UTC)", "Posting", "Skills", "Gaps")
    for r in records:
        table.add_row(
            str(r.id),
            r.created_at.strftime("%Y-%m-%d %H:%M"),
            escape(r.posting_source),
            escape(", ".join(r.skills)),
            escape(", ".join(r.gaps)),
        )
    console.print(table)


@app.command()
def web(
    ctx: typer.Context,
    port: Annotated[int, typer.Option(help="Where to serve it.")] = 8000,
) -> None:
    """Open the web app in your browser: http://localhost:8000. Only this computer can reach it."""
    import uvicorn

    from applypilot.api.main import create_app

    settings: Settings = ctx.obj
    if not settings.web_dir.is_dir():
        console.print(
            "[yellow]The pages aren't built yet, so there is only the API.[/] To build them "
            "(needs Node.js 20 or newer): [bold]npm --prefix web ci[/], then "
            "[bold]npm --prefix web run build[/]."
        )
    console.print(f"ApplyPilot is at [bold]http://localhost:{port}[/]. Press Ctrl+C to stop it.")
    uvicorn.run(create_app(settings), host="127.0.0.1", port=port, log_level="warning")


@app.command()
def mcp(ctx: typer.Context) -> None:
    """Serve the tracker and the posting fetcher to MCP clients. A client starts this, not you."""
    from applypilot.mcp_server.server import build_server  # slow import, only needed here

    settings: Settings = ctx.obj
    build_server(SQLiteTracker(settings.db_path), build_posting_stages(settings)).run()


@app.command()
def doctor(ctx: typer.Context) -> None:
    """Check config, profile, database, and the LLM and embedding connections."""
    settings: Settings = ctx.obj
    table = Table("Check", "Result", title=f"ApplyPilot {__version__}")
    table.add_row("Python", platform.python_version())
    table.add_row(
        "Components", ", ".join(f"{k}={v}" for k, v in settings.components.model_dump().items())
    )
    table.add_row("Profile", _check_profile(settings))
    try:
        SQLiteTracker(settings.db_path)
        table.add_row("Tracker DB", f"[green]ok[/] {escape(str(settings.db_path))}")
    except TrackerError as exc:
        table.add_row("Tracker DB", f"[red]{escape(str(exc))}[/]")
    table.add_row("LLM", _check_llm(settings))
    table.add_row("Embeddings", _check_embeddings(settings))
    console.print(table)


def _check_profile(settings: Settings) -> str:
    try:
        docs = load_profile(settings.profile_dir)
    except ProfileError as exc:
        return f"[red]{escape(str(exc))}[/]"
    if not docs:
        return f"[red]no PDF, .docx, .md or .txt files in {escape(str(settings.profile_dir))}[/]"
    if is_example(docs):
        return f"[yellow]using the example resume; add your own files to {settings.profile_dir}[/]"
    return f"[green]{len(docs)} file(s)[/]"


def _check_llm(settings: Settings) -> str:
    llm = settings.llm
    target = escape(f"{llm.model} @ {llm.base_url}")
    if llm.provider == "fake":
        return "fake (no network)"
    start = time.perf_counter()
    try:
        reply = build_llm(llm).chat(
            [ChatMessage(role="user", content="Reply with the single word OK.")]
        )
    except LLMError as exc:
        return f"[red]failed[/] {target}\n{escape(str(exc))}"
    seconds = time.perf_counter() - start
    return f"[green]ok[/] {target} replied {escape(reply.content.strip()[:40])!r} in {seconds:.1f}s"


def _check_embeddings(settings: Settings) -> str:
    if settings.components.embedder != "openai_compat":
        return f"{settings.components.embedder} (no model needed)"
    emb = settings.embedding
    target = escape(f"{emb.model} @ {emb.base_url}")
    start = time.perf_counter()
    try:
        [vector] = OpenAICompatEmbedder(emb).embed(["Python"])
    except LLMError as exc:
        return f"[red]failed[/] {target}\n{escape(str(exc))}"
    seconds = time.perf_counter() - start
    return f"[green]ok[/] {target} gave a {len(vector)}-number vector in {seconds:.1f}s"


def _short(value: object) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= 60 else f"{text[:59]}…"


def _print_trace(result: RunResult) -> None:
    total = sum(span.duration_ms for span in result.trace)
    table = Table("Step", "ms", "Details", title=f"Trace ({total:.1f} ms)")
    for span in result.trace:
        details = ", ".join(f"{k}={_short(v)}" for k, v in span.attributes.items())
        table.add_row(span.name, f"{span.duration_ms:.1f}", escape(details))
    console.print(table)
