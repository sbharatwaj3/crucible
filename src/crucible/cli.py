"""The `crucible` command."""

from __future__ import annotations

import asyncio
import re
import sys
from dataclasses import replace
from pathlib import Path
from typing import Annotated, Literal

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.table import Column, Table

from . import runtime, settings
from .contracts import (
    AGENT_NAMES,
    FAMILIES,
    AgentId,
    ArenaMode,
    BuildSession,
    IdeationBrief,
    PipelineEntryKind,
    ProviderHealth,
    Size,
)
from .engine.replay import ReplaySession
from .engine.store import Store, default_runs_dir, export_run
from .engine.tournament import CrucibleEngine
from .foundry.scheduler import BuildRequest
from .providers import registry, usage
from .providers.catalog import model_label
from .providers.registry import build_providers, run_doctor, run_write_check
from .share import Rooms

app = typer.Typer(
    help="Several AIs argue about your question until one idea is left. Type just `crucible` to start.",
    invoke_without_command=True,
    add_completion=False,
    pretty_exceptions_show_locals=False,
)
RunId = Annotated[str, typer.Argument(help="Run id, a unique prefix of one, or 'latest'.")]
Models = Annotated[
    str | None,
    typer.Option("--models", "-m", help="Who takes part, and only these: claude,gemini or claude=opus,claude=haiku, or `best` for the strongest of each. "
                 "Left out, everyday models work and the strongest are called in for what is hard."),
]
Lead = Annotated[
    Literal["claude", "gpt", "gemini"] | None,
    typer.Option("--lead", help="Who leads: reads your prompt, draws the plan and hands out the work. Normally the `lead` of the settings, which is claude."),
]
Room = Annotated[ArenaMode, typer.Option(help="Which room to watch it in.")]
Effort = Annotated[str, typer.Option(help="standard, high or max.")]
HowBig = Annotated[
    Literal["auto", "quick", "normal", "full"],
    typer.Option("--size", "-s", help="How big a project it is. This decides the stages, the models and when it stops and asks."),
]
Yes = Annotated[bool, typer.Option("--auto-ship", "--yes", "-y", help="Build without asking for a yes to the plan first.")]
PromptFile = Annotated[Path | None, typer.Option("--prompt-file", "-f", help="Read the prompt from this text file.", exists=True, dir_okay=False)]
NoKills = Annotated[bool, typer.Option("--no-kill-list", help="Drop the patterns that are forbidden by default. --kill still counts.")]
Duels = Annotated[list[str] | None, typer.Option("--duel", help="A part that all models build, and the best one stays. Repeatable.")]
Rules = Annotated[list[str] | None, typer.Option("--constraint", "-c", help="Must hold. Repeatable.")]
Timeout = Annotated[int | None, typer.Option(min=60, help="Seconds each model gets for one piece of work. Normally goes by the size.")]
Headless = Annotated[bool, typer.Option("--headless", help="No window: progress to stderr, the result to stdout.")]
Mock = Annotated[bool, typer.Option("--mock", help="Scripted models, but real files, git and tests. Free.")]
Speed = Annotated[float, typer.Option(min=0, help="Pace of a mock run; 0 is instant.")]


def build_brief(topic: str, *, constraint: list[str], kill: list[str], no_kill_list: bool = False, **fields) -> IdeationBrief:
    brief = IdeationBrief(topic=topic, constraints=constraint, **fields)
    brief.kill_list = [*([] if no_kill_list else brief.kill_list), *kill]
    return brief


def _words(topic: str | None, file: Path | None) -> str | None:
    """The prompt, from the command line or from a file: a long one does not fit on a command line."""
    if topic and file:
        typer.echo("Give the prompt or a file with it, not both.", err=True)
        raise typer.Exit(2)
    return file.read_text(encoding="utf-8-sig", errors="replace") if file else topic


@app.callback()
def home(ctx: typer.Context, lead: Lead = None) -> None:
    if ctx.invoked_subcommand:
        if lead:  # `crucible --lead gpt run ...` means the same as `crucible run ... --lead gpt`
            ctx.default_map = {ctx.invoked_subcommand: {"lead": lead}}
        return
    if not sys.stdout.isatty():
        typer.echo(ctx.get_help())
        return
    if lead and AgentId(lead) not in registry.installed():
        typer.echo(f"{AGENT_NAMES[AgentId(lead)]} is not installed, so it cannot lead. `crucible doctor` says how to add it.", err=True)
        raise typer.Exit(2)
    _window("home", lead=_lead(lead))


def _lead(lead: str | None) -> AgentId | None:
    return AgentId(lead) if lead else None


@app.command()
def demo(mode: Annotated[ArenaMode, typer.Option(help="Which room.")] = ArenaMode.WARROOM) -> None:
    """Watch a scripted debate, step by step. Calls no models."""
    if not sys.stdout.isatty():
        _headless(runtime.build_session(runtime.demo_brief(mode), mock=True, speed=0))
        return
    _window("demo", mode)


def _window(start: str, mode: ArenaMode | None = None, lead: AgentId | None = None) -> None:
    from .desk import Desk
    from .tui import WarRoomApp

    desk = Desk(lead)
    WarRoomApp(desk=desk, start=start, mode=mode or desk.settings.mode).run()


@app.command()
def folder(
    path: Annotated[str | None, typer.Argument(help="The new folder. It is made if it is not there. Leave out to see the one in use.")] = None,
) -> None:
    """Show or change where everything Crucible makes is kept."""
    if path is None:
        typer.echo(settings.folder())
        return
    _keep_in(path)


def _keep_in(words: str) -> None:
    from .desk import Desk

    try:
        typer.echo(f"From now on everything goes into {Desk().keep_in(words)}")
    except ValueError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(2) from None


def _ask_where(window: bool, mock: bool) -> None:
    """The home screen asks this too. Without a window nobody can answer, so what is made goes to ~/crucible."""
    if window and not mock and not settings.asked():
        typer.echo("Where should Crucible keep everything it makes? Each program gets a folder of its own in there.")
        _keep_in(typer.prompt("Folder", default=str(settings.suggestion())))


def _find_run(store: Store, run_id: str) -> str:
    try:
        return store.resolve_run_id(run_id)
    except LookupError as e:
        typer.echo(f"{e} See `crucible history`, or start one with `crucible run`.", err=True)
        raise typer.Exit(1) from None


@app.command()
def doctor(
    write_check: Annotated[bool, typer.Option("--write-check", help="Also let each one change a file in a throwaway folder.")] = False,
) -> None:
    """Check which models are installed, signed in and answering."""
    console = Console()
    with console.status("Asking each model for a one-word answer"):
        report, rooms = asyncio.run(_check_up())
    if write_check:
        able = {h.agent for h in report if h.ok}
        with console.status("Letting each of them change a file in a throwaway folder"):
            written = asyncio.run(run_write_check({a: p for a, p in build_providers().items() if a in able}))
        for h in report:
            if w := next((w for w in written if w.agent == h.agent), None):
                h.ok, h.error, h.fix = w.ok, w.error, w.fix
    table = Table("Model", "Status", "Time", "Limit left", "Binary", box=None, pad_edge=False)
    for h in report:
        status = "[green]ready[/]" if h.ok else "[red]not ready[/]"
        table.add_row(AGENT_NAMES[h.agent], status, f"{h.latency_ms / 1000:.1f}s", str(rooms.get(h.agent, "does not say")), h.binary_found or "not found")
    console.print(table)
    for h in report:
        if not h.ok:
            console.print(f"\n{AGENT_NAMES[h.agent]}: {h.error}", markup=False)
            if h.fix:
                console.print(f"  Fix: {h.fix}", markup=False)
    console.print(f"\n{AGENT_NAMES[settings.load().lead.family]} leads. Change that with --lead, or for good in {settings._path()}", soft_wrap=True, highlight=False)
    ready = sum(h.ok for h in report)
    if 0 < ready < len(report):
        console.print("\nThat is enough to start: a missing model simply sits out.")
    raise typer.Exit(0 if ready else 1)


async def _check_up() -> tuple[list[ProviderHealth], Rooms]:
    return await asyncio.gather(run_doctor(build_providers()), usage.rooms(FAMILIES, settings.load().budgets))


@app.command()
def run(
    topic: Annotated[str | None, typer.Argument(help="What to ideate on. Leave out to fill in a brief.")] = None,
    prompt_file: PromptFile = None,
    no_kill_list: NoKills = False,
    domain: Annotated[str, typer.Option(help="Field the idea lives in.")] = "general",
    constraint: Annotated[list[str] | None, typer.Option("--constraint", "-c", help="Must hold. Repeatable.")] = None,
    kill: Annotated[list[str] | None, typer.Option("--kill", "-k", help="Forbidden pattern. Repeatable.")] = None,
    models: Annotated[
        str | None,
        typer.Option("--models", "-m", help="Who debates: claude,gemini or claude=opus,claude=haiku. One debates itself."),
    ] = None,
    lead: Lead = None,
    mode: Annotated[ArenaMode, typer.Option(help="Ruleset and staging.")] = ArenaMode.WARROOM,
    effort: Annotated[str, typer.Option(help="standard, high or max.")] = "high",
    no_web: Annotated[bool, typer.Option("--no-web", help="Turn off live web research.")] = False,
    timeout: Annotated[int, typer.Option(min=30, help="Seconds each model gets per turn.")] = 420,
    headless: Annotated[bool, typer.Option("--headless", help="No TUI: progress to stderr, blueprint to stdout.")] = False,
    mock: Annotated[bool, typer.Option("--mock", help="Scripted demo. Calls no models.")] = False,
    speed: Annotated[float, typer.Option(min=0, help="Pace of a mock run; 0 is instant.")] = 1.0,
) -> None:
    """Start a debate."""
    brief, topic = None, _words(topic, prompt_file)
    if topic is not None:
        try:
            brief = build_brief(
                topic, constraint=constraint or [], kill=kill or [], no_kill_list=no_kill_list, domain=domain, mode=mode, effort=effort,
                web_research=not no_web, timeout_seconds_per_turn=timeout,
            )
        except ValidationError as e:
            first = e.errors()[0]
            typer.echo(f"{first['loc'][0]}: {first['msg']}", err=True)
            raise typer.Exit(2) from None

    window = sys.stdout.isatty() and not headless
    if brief is None:
        if not window:
            typer.echo("Give a topic: crucible run \"your topic\" --headless", err=True)
            raise typer.Exit(2)
        _window("demo" if mock else "ask", mode, _lead(lead))
        return
    lead = _lead(lead)
    picks = _picks(models, mock, lead)
    _ask_where(window, mock)
    if mock:
        typer.echo("The demo is scripted: it answers its own question, not yours.", err=True)
        brief = runtime.demo_brief(mode)
    session = runtime.build_session(brief, picks=picks, mock=mock, speed=speed, lead=lead)
    if not window:
        _headless(session)
        return

    from .desk import Desk
    from .tui import WarRoomApp

    WarRoomApp(session, desk=Desk(lead), mode=mode).run()


def _picks(models: str | None, mock: bool, lead: AgentId | None = None) -> list[registry.Pick]:
    """What was asked for, or else everything that is installed."""
    try:
        picks = registry.parse_picks(models) if models else []
    except ValueError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(2) from None
    if lead and picks and lead not in {p.family for p in picks}:
        typer.echo(f"{AGENT_NAMES[lead]} can only lead if it takes part. Add it to --models.", err=True)
        raise typer.Exit(2)
    if mock:
        return picks
    if picks:
        picks = registry.resolve(picks)
    else:
        chosen = settings.load()
        picks = [registry.Pick(family, chosen.models.get(family), model_label(chosen.models.get(family)))
                 for family in registry.installed() if family not in chosen.off or family == lead]
        if lead and lead not in {p.family for p in picks}:
            typer.echo(f"{AGENT_NAMES[lead]} is not installed, so it cannot lead. `crucible doctor` says how to add it.", err=True)
            raise typer.Exit(2)
        if not picks:
            typer.echo("No model is ready. Type `crucible` and open My models to see how to add one.", err=True)
            raise typer.Exit(1)
        picks = registry.fitting(picks) if chosen.fitting else registry.resolve(picks)
    typer.echo("Models: " + ", ".join(
        f"{AGENT_NAMES[p.family]} {p.label}" + (f" ({model_label(p.strongest)} for what is hard)" if p.strongest else "") for p in picks), err=True)
    return picks


def _headless(session: CrucibleEngine) -> None:
    try:
        asyncio.run(runtime.run_headless(session, Console(stderr=True)))
    except KeyboardInterrupt:
        typer.echo("Stopped. What happened so far is saved; see `crucible history`.", err=True)
        raise typer.Exit(130) from None
    if session.result is None:
        raise typer.Exit(1)
    typer.echo((Path(session.result.export_dir) / "CHAMPION_BLUEPRINT.md").read_text(encoding="utf-8"))


@app.command()
def replay(
    run_id: RunId = "latest",
    speed: Annotated[float, typer.Option(min=1, max=10, help="1 to 10.")] = 4.0,
    mode: Annotated[ArenaMode | None, typer.Option(help="Stage it differently.")] = None,
) -> None:
    """Watch a saved run again."""
    from .desk import Desk
    from .tui import WarRoomApp

    store = Store()
    session = ReplaySession(store, _find_run(store, run_id), speed=speed, mode=mode)
    WarRoomApp(session, desk=Desk(), mode=session.mode).run()


@app.command()
def history() -> None:
    """List past runs and the all-time leaderboard."""
    console = Console()
    store = Store()
    store.tidy()
    runs = store.list_runs()
    if not runs:
        console.print("No runs yet. Start one with: crucible run \"your topic\"")
        return
    table = Table(Column("Run", no_wrap=True), "Topic", "Mode", "Champion", "Origin", box=None, pad_edge=False)
    for r in runs:
        origin = AGENT_NAMES[r.winner] if r.winner else ""
        outcome = r.champion or {"running": "unfinished"}.get(r.status, r.status)
        table.add_row(r.run_id.split("_")[0], r.topic, r.mode.value + (" (mock)" if r.mock else ""), outcome, origin)
    console.print(table)
    board = Table("Model", "Runs", "Wins", "Win rate", "Kills", "Fatal hits", "Ideas saved", box=None, pad_edge=False)
    rows = store.leaderboard()
    if any(row.runs for row in rows):
        for row in rows:
            counts = (row.concepts_killed, row.fatal_attacks_landed, row.champions_saved)
            board.add_row(AGENT_NAMES[row.agent], str(row.runs), str(row.wins), f"{row.win_rate:.0%}",
                          *map(str, counts))
        console.print()
        console.print(board)


@app.command()
def status(run_id: RunId = "latest") -> None:
    """How a debate or a build is doing, in a few plain lines. Works while it runs in another window."""
    from .status import describe

    store = Store()
    store.tidy()
    typer.echo(describe(store, _find_run(store, run_id)))


@app.command()
def export(
    run_id: RunId = "latest",
    out: Annotated[Path | None, typer.Option(help="Folder to write into. Normally the one `crucible folder` names.")] = None,
) -> None:
    """Write a saved run's Markdown files again."""
    store = Store()
    found = _find_run(store, run_id)
    try:
        folder = export_run(store, found, (out or default_runs_dir()) / found)
    except LookupError as e:
        typer.echo(f"{e} Start a new one with `crucible run`.", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Saved to {folder}")


# --- the second act: from an idea to a program ------------------------------------------------------


@app.command()
def ship(
    topic: Annotated[str | None, typer.Argument(help="What the program should be about.")] = None,
    prompt_file: PromptFile = None,
    size: HowBig = "auto",
    timeout: Annotated[int, typer.Option(min=30, help="Seconds each model gets per turn of the debate.")] = 420,
    build_timeout: Annotated[int | None, typer.Option(min=60, help="Seconds for one piece of the build. Normally goes by the size.")] = None,
    no_kill_list: NoKills = False,
    domain: Annotated[str, typer.Option(help="Field the idea lives in.")] = "general",
    constraint: Rules = None,
    kill: Annotated[list[str] | None, typer.Option("--kill", "-k", help="Forbidden pattern. Repeatable.")] = None,
    models: Models = None,
    lead: Lead = None,
    mode: Room = ArenaMode.WARROOM,
    duel: Duels = None,
    out: Annotated[Path | None, typer.Option(help="Folder of the new project. Normally one of its own where `crucible folder` says.")] = None,
    auto_ship: Yes = False,
    effort: Effort = "high",
    no_web: Annotated[bool, typer.Option("--no-web", help="Turn off live web research.")] = False,
    headless: Headless = False,
    mock: Mock = False,
    speed: Speed = 1.0,
) -> None:
    """Debate a question, then build the winning idea and test it."""
    topic = _words(topic, prompt_file)
    if not topic:
        typer.echo("Say what the program should be about, or give a file with --prompt-file.", err=True)
        raise typer.Exit(2)
    window = sys.stdout.isatty() and not headless
    if not window and not auto_ship:
        typer.echo("Without a window nobody can say yes to the plan. Add --auto-ship to build it without asking.", err=True)
        raise typer.Exit(2)
    try:
        brief = build_brief(topic, constraint=constraint or [], kill=kill or [], no_kill_list=no_kill_list, domain=domain, mode=mode, effort=effort,
                            web_research=not no_web, timeout_seconds_per_turn=timeout)  # fmt: skip
    except ValidationError as e:
        typer.echo(f"{e.errors()[0]['loc'][0]}: {e.errors()[0]['msg']}", err=True)
        raise typer.Exit(2) from None
    lead = _lead(lead)
    picks = _picks(models, mock, lead)
    _ask_where(window, mock)
    if mock:
        typer.echo("The demo is scripted: it answers its own question, not yours.", err=True)
        brief = runtime.demo_brief(mode)
    _play(
        runtime.build_ship(brief, out=out, parent=settings.folder(), picks=picks, duels=duel or [], auto_ship=auto_ship,
                           size=_size(size), timeout=build_timeout, lead=lead, mock=mock, speed=speed if window else 0 if mock else 1),
        window,
    )  # fmt: skip


@app.command()
def build(
    spec: Annotated[str, typer.Argument(help="What to build: in your own words, or a text file with a plan, a specification or a blueprint.")],
    size: HowBig = "auto",
    auto_ship: Yes = False,
    constraint: Rules = None,
    models: Models = None,
    lead: Lead = None,
    mode: Room = ArenaMode.WARROOM,
    duel: Duels = None,
    out: Annotated[Path | None, typer.Option(help="Folder of the new project. Normally one of its own where `crucible folder` says.")] = None,
    effort: Effort = "high",
    timeout: Timeout = None,
    headless: Headless = False,
    mock: Mock = False,
    speed: Speed = 1.0,
) -> None:
    """Build something you have already decided on, without a debate. Each model says once how it would do it."""
    file = _file(spec)
    text = file.read_text(encoding="utf-8-sig", errors="replace") if file else spec
    if not text.strip():
        typer.echo(f"{spec} is empty.", err=True)
        raise typer.Exit(2)
    title = runtime.title_of(text)
    _ask_where(sys.stdout.isatty() and not headless, mock)
    _build(
        BuildRequest(entry_kind=PipelineEntryKind.BUILD, title=title, spec=text, mode=mode, effort=effort, mock=mock, timeout_seconds=timeout,
                     repo=(out or runtime.free_folder(settings.folder(), title)).resolve(), duels=duel or [], constraints=constraint or [],
                     size=_size(size), council=True, lead=_lead(lead)),
        models, headless, speed, auto_ship,
    )  # fmt: skip


@app.command()
def feat(
    feature: Annotated[str, typer.Argument(help="What should be new.")],
    repo: Annotated[Path, typer.Option(help="Any folder of the project.", exists=True, file_okay=False)] = Path("."),
    branch: Annotated[str | None, typer.Option(help="Name of the new branch. Normally crucible/<name>.")] = None,
    constraint: Rules = None,
    models: Models = None,
    lead: Lead = None,
    mode: Room = ArenaMode.WARROOM,
    duel: Duels = None,
    effort: Effort = "high",
    auto_ship: Yes = False,
    timeout: Timeout = None,
    headless: Headless = False,
    mock: Mock = False,
    speed: Speed = 1.0,
) -> None:
    """Add something to an existing project, on a branch of its own. Your files stay as they are."""
    if not feature.strip():
        typer.echo("Say what should be new.", err=True)
        raise typer.Exit(2)
    _ask_where(sys.stdout.isatty() and not headless, mock)
    _build(
        BuildRequest(entry_kind=PipelineEntryKind.FEAT, title=runtime.title_of(feature), spec=feature, repo=repo.resolve(), new=False, branch=branch,
                     mode=mode, effort=effort, mock=mock, timeout_seconds=timeout, duels=duel or [], constraints=constraint or [], lead=_lead(lead)),
        models, headless, speed, auto_ship,
    )  # fmt: skip


@app.command()
def resume(
    run_id: RunId = "latest",
    models: Models = None,
    lead: Lead = None,
    mode: Annotated[ArenaMode | None, typer.Option(help="Watch it in another room.")] = None,
    headless: Headless = False,
    mock: Annotated[bool, typer.Option("--mock", help="Not needed: a demo is always gone on with as a demo.")] = False,
    speed: Speed = 1.0,
) -> None:
    """Go on with a build that was stopped, or try again what it could not finish."""
    window, lead = sys.stdout.isatty() and not headless, _lead(lead)
    try:
        session = runtime.resume_foundry(run_id, picks=lambda: _picks(models, False, lead), lead=lead, mode=mode, speed=speed if window else 0)
    except LookupError as e:
        typer.echo(f"{e} See `crucible history`.", err=True)
        raise typer.Exit(1) from None
    _play(session, window)


def _size(words: str) -> Size | None:
    return None if words == "auto" else words


def _file(words: str) -> Path | None:
    """Whether somebody named a file. A name with a typo must not be built as if it were an idea."""
    try:
        path = Path(words).expanduser()
        if path.is_file():
            return path
    except (OSError, ValueError):
        return None
    if re.fullmatch(r"\S+\.(md|txt|markdown|rst)", words.strip()):
        typer.echo(f"There is no file {words}.", err=True)
        raise typer.Exit(2)
    return None


def _build(request: BuildRequest, models: str | None, headless: bool, speed: float, yes: bool = False) -> None:
    window = sys.stdout.isatty() and not headless
    request = replace(request, auto_ship=yes or not window)  # typed without a window, the command itself is the yes
    _play(runtime.build_foundry(request, picks=_picks(models, request.mock, request.lead), speed=speed if window else 0 if request.mock else 1), window)


def _play(session: BuildSession, window: bool) -> None:
    """Watch it, or print it. Ends with 1 if anything is left undone."""
    if window:
        from .desk import Desk
        from .tui import WarRoomApp

        WarRoomApp(session, desk=Desk(), mode=session.mode).run()
        return
    try:
        asyncio.run(runtime.run_headless(session, Console(stderr=True)))
    except KeyboardInterrupt:
        typer.echo("Stopped. Go on with: crucible resume", err=True)
        raise typer.Exit(130) from None
    if (done := session.result) is None:
        raise typer.Exit(1)
    good = done.all_tests_passed and not done.escalated_nodes and not done.blocked_nodes
    typer.echo(f"{done.project_name}: {len(done.merged_nodes)} parts joined, {done.total_tests_passed} tests pass"
               + ("" if good else ", but not everything is finished"))  # fmt: skip
    typer.echo(f"Folder: {done.output_repo_path}\nBranch: {done.final_branch}")
    if done.how_to_run:
        typer.echo(f"Start it with: {done.how_to_run}")
    if done.pr_summary_path:
        typer.echo(f"Summary: {done.pr_summary_path}")
    for node in (*done.escalated_nodes, *done.blocked_nodes):
        typer.echo(f"Not finished: {node}")
    if known := [k for k in done.known_problems if not k.minor]:
        typer.echo(f"Known problems: {len(known)}, listed in BUILD_DEBRIEF.md")
    if not good:
        typer.echo(f"Try those again with: crucible resume {done.run_id}")
        raise typer.Exit(1)


def main() -> None:
    if sys.argv[1:2] == ["room"]:  # `war room`, typed as two words
        del sys.argv[1]
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    app()
