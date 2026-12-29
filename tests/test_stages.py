"""One builder, in stages: sizes, who gets the strong model, the limit, the short planning round, and the start check."""

import asyncio
import itertools
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_v2_foundry import CLAUDE, GEMINI, GPT, SEATS, FakeModel, ok, shop  # noqa: F401  (shop is a fixture)
from typer.testing import CliRunner

from crucible import runtime, settings
from crucible.cli import app
from crucible.contracts import (
    ASSEMBLY,
    FOUNDATION,
    ArenaEvent,
    ArenaMode,
    GateDecision,
    IdeationBrief,
    PipelineEntryKind,
    ProofFailure,
    Proposal,
    ProviderQuotaStatus,
    SizeReading,
    StagedDraft,
    StageDraft,
    find_work,
)
from crucible.engine.store import Store
from crucible.foundry import architect, look, sizes, toolchain
from crucible.providers import ClaudeProvider, GeminiProvider, GptProvider
from crucible.providers.catalog import ModelOption, everyday
from crucible.providers.registry import Pick, build_providers, fitting

# ruff: noqa: ASYNC240, F811


def stage(title: str, hard: bool = False) -> StageDraft:
    return StageDraft(title=title, blurb=f"Adds {title}.", instructions=f"Make {title}.", acceptance_checks=[f"{title} works", "it starts"], hard=hard)


def staged(*stages: StageDraft, **changes) -> StagedDraft:
    fields = dict(
        project_name="tide", summary="A sea. It moves.", stack="node", packages=["vite"], design="THE DESIGN: blue.", how_to_run="node src/main.js",
        start_check="node src/main.js --no-open", stages=list(stages) or [stage("First light"), stage("Fish", hard=True), stage("Finish")],
    )  # fmt: skip
    return StagedDraft(**fields | changes)


_numbers = itertools.count()


def lay_part(path: Path, globs: list[str], text: str) -> None:
    """What somebody writes who may write everything: never the same twice."""
    (path / "tests").mkdir(exist_ok=True)
    (path / "file.py").write_text(f"# {text} {next(_numbers)}\n", encoding="utf-8")
    (path / "tests/file.test.js").write_text("// a test\n", encoding="utf-8")


def ready(s, monkeypatch):
    """The checker of these tests can start programs too, and the project files are really there."""

    async def new_repository(profile, name, packages):
        root = Path(profile.root_path)
        root.mkdir(parents=True, exist_ok=True)
        for file, text in toolchain.toolchain_files(profile.stack, name, packages).items():
            (root / file).write_text(text, encoding="utf-8")
        return "b" * 40

    monkeypatch.setattr("crucible.foundry.scheduler.create_repository", new_repository)
    monkeypatch.setattr("test_v2_foundry.lay_part", lay_part)
    s.starts = []

    async def starts(path, profile, command):
        text = "\n".join(p.read_text(encoding="utf-8") for p in path.glob("*.py"))
        s.starts.append(command)
        if "NO START" not in text:
            return None
        return ProofFailure(reproducer_file="", test_command=["node"], exit_code=1, stdout_tail="", stderr_tail="", root_cause_summary="It does not start: boom")

    s.checker.starts = starts
    return s


# ---------------------------------------------------------------- the build


async def test_one_builder_makes_every_stage_and_a_rival_looks_at_what_is_risky(shop, monkeypatch):
    s = ready(shop(SEATS, staged(), size="full"), monkeypatch)
    result = await s.run()
    assert [(t.kind, t.node, t.agent) for t in s.turns] == [("build", FOUNDATION, CLAUDE), ("build", "stage-2", CLAUDE), ("integrate", ASSEMBLY, CLAUDE)]
    assert [a[0] for a in s.checker.asked] == ["stage-2", ASSEMBLY] and all(a[2] != CLAUDE for a in s.checker.asked)
    assert result.merged_nodes == [FOUNDATION, "stage-2", ASSEMBLY] and result.all_tests_passed and result.how_to_run == "node src/main.js"
    assert s.starts == ["node src/main.js --no-open"] * 3  # after every stage somebody can try it
    first, second, last = (t.prompt for t in s.turns)
    assert all("THE DESIGN: blue." in p and "It has to start at the end" in p for p in (first, second, last))
    assert "Nothing exists yet" in first and "(done)" not in first and "Read `PROGRESS.md` first" in second and "1. First light: Adds First light.  (done)" in second
    assert (Path(s.turns[0].cwd) / ".warroom/REQUEST.md").read_text() == "A shop\n\nSell things."


async def test_the_words_of_the_user_reach_the_builder_even_after_a_debate(shop, monkeypatch):
    s = ready(shop(SEATS, staged(), asked="It must have whales."), monkeypatch)
    await s.run()
    assert "It must have whales." in s.plan_prompts[0][1]
    assert "It must have whales." in (Path(s.turns[-1].cwd) / ".warroom/REQUEST.md").read_text()


async def test_the_next_stage_sees_how_it_looked(shop, monkeypatch):
    s = ready(shop(SEATS, staged()), monkeypatch)
    look_ = s.checker.starts

    async def starts(path, profile, command):
        (path / ".warroom").mkdir(exist_ok=True)
        (path / look.PICTURE).write_bytes(f"picture {len(s.starts)}".encode())
        return await look_(path, profile, command)

    s.checker.starts = starts
    seen = []
    s.work = lambda t: seen.append((t.cwd / look.PICTURE).read_bytes() if (t.cwd / look.PICTURE).exists() else None)
    result = await s.run()
    assert seen == [None, b"picture 0", b"picture 1"]
    assert "screen.png" not in s.turns[0].prompt and "Look at it before you change anything" in s.turns[1].prompt
    folder = Path(s.store.load_events(result.run_id)[-1].payload["export_dir"])
    assert [p.name for p in sorted((folder / "screens").iterdir())] == ["1-foundation.png", "2-stage-2.png", "3-assembly.png"]
    assert "`screens`" in (folder / "BUILD_DEBRIEF.md").read_text(encoding="utf-8")


async def test_a_program_that_does_not_start_is_repaired_before_anything_is_joined(shop, monkeypatch):
    s = ready(shop(SEATS, staged()), monkeypatch)
    s.work = lambda t: lay_part(t.cwd, t.globs, "NO START") or ok(t) if t.kind == "build" and t.node == FOUNDATION else None
    result = await s.run()
    assert [k for k, _, _ in s.turns_on(FOUNDATION)] == ["build", "fix"] and "It does not start: boom" in s.reasons(FOUNDATION)
    assert result.merged_nodes == [FOUNDATION, "stage-2", ASSEMBLY]


async def test_when_a_stage_fails_for_good_what_was_there_before_still_starts(shop, monkeypatch):
    s = ready(shop(SEATS, staged()), monkeypatch)
    s.work = lambda t: lay_part(t.cwd, t.globs, f"BUG {t.kind}{t.attempt}") or ok(t) if t.node == "stage-2" else None
    result = await s.run()
    assert result.merged_nodes == [FOUNDATION] and result.escalated_nodes == ["stage-2"] and result.how_to_run
    assert "BUG" not in (s.tmp / "out/file.py").read_text()


async def test_another_model_goes_on_when_the_builder_has_to_rest(shop, monkeypatch):
    s = ready(shop(SEATS, staged()), monkeypatch)

    def work(turn):
        if turn.agent == CLAUDE and turn.node == "stage-2":
            (turn.cwd / "half.js").write_text("half")
            result = ok(turn)
            return result.model_copy(update={"ok": False, "rate_limited": True, "error_message": "limit"})

    s.work = work
    result = await s.run()
    who = [t.agent for t in s.turns if t.node == "stage-2"]
    assert who[0] == CLAUDE and who[1] != CLAUDE and result.all_tests_passed
    assert "Somebody started this" in [t for t in s.turns if t.node == "stage-2"][1].prompt


# ---------------------------------------------------------------- which model, how much


class Two(FakeModel):
    """A seat with an everyday model and a stronger one."""

    def __init__(self, agent, s, name="everyday"):
        super().__init__(agent, s)
        self.name = name
        self.stronger = Two(agent, s, "strongest") if name == "everyday" else None

    async def invoke_structured(self, *, response_model, effort, **kw):
        self.shop.calls.append((response_model.__name__, self.agent_id, self.name, effort))
        if response_model is SizeReading:
            return SizeReading(size=self.shop.big, why="Because.")
        if response_model is Proposal:
            return Proposal(approach=f"IDEA OF {self.agent_id.value}", first_version="x", hardest_part="y", leave_out=[])
        return await super().invoke_structured(response_model=response_model, effort=effort, **kw)

    async def invoke_workspace(self, *, prompt, effort, max_turns, timeout_seconds, **kw):
        self.shop.calls.append((*find_work(prompt)[:2], self.name, effort, max_turns, timeout_seconds))
        return await super().invoke_workspace(prompt=prompt, effort=effort, max_turns=max_turns, timeout_seconds=timeout_seconds, **kw)


def with_two(s, big="normal"):
    s.calls, s.big = [], big
    s.providers = {a: Two(a, s) for a in s.seats}
    return s


async def test_strong_models_are_only_called_for_what_is_hard(shop, monkeypatch):
    s = with_two(ready(shop(SEATS, staged(), size=None, council=True), monkeypatch))
    await s.run()
    names = [c[0] for c in s.calls]
    assert names == ["SizeReading", "Proposal", "Proposal", "StagedDraft", "build", "build", "integrate"]
    by = {c[0] if c[0] != "build" else c[1]: c for c in s.calls}
    assert by["SizeReading"][2:] == ("everyday", "standard")
    assert by["Proposal"][2] == by["StagedDraft"][2] == "strongest" and by["StagedDraft"][3] == "high"
    assert by[FOUNDATION][2:4] == by["integrate"][2:4] == ("everyday", "standard")
    assert by["stage-2"][2:4] == ("strongest", "high")
    assert {c[1] for c in s.calls if c[0] == "Proposal"} == {GEMINI, GPT}  # the architect does not write to itself
    plan = s.plan_prompts[-1][1]
    assert "IDEA OF gemini" in plan and "IDEA OF gpt" in plan and "2 to 4 stages" in plan
    gate = s.of("launch_gate_ready")[0].payload
    assert (gate["size"], gate["why"], gate["minutes"]) == ("normal", "Because.", sizes.SCALES["normal"].minutes)


async def test_a_small_thing_is_built_without_any_strong_model_or_round_of_advice(shop, monkeypatch):
    s = with_two(ready(shop(SEATS, staged(stage("All", hard=True), stage("Rest")), size=None, council=True), monkeypatch), big="quick")
    await s.run()
    assert {c[2] for c in s.calls} == {"everyday"} and "Proposal" not in [c[0] for c in s.calls]
    assert [a[0] for a in s.checker.asked] == [ASSEMBLY]


async def test_what_fails_twice_goes_to_the_strongest_model(shop, monkeypatch):
    s = with_two(ready(shop(SEATS, staged(), size="quick"), monkeypatch))
    s.drafts = [staged(stage("All"), stage("Rest"))]
    s.work = lambda t: lay_part(t.cwd, t.globs, f"BUG {t.attempt}") or ok(t) if t.node == FOUNDATION and t.attempt < 3 else None
    await s.run()
    assert [c[2] for c in s.calls if c[1] == FOUNDATION] == ["everyday", "everyday", "strongest"]


async def test_the_limit_of_a_size_stops_the_build_and_resume_goes_on(shop, monkeypatch):
    s = ready(shop(SEATS, staged(), size="quick"), monkeypatch)
    s.drafts = [staged(stage("All"), stage("Rest"))]

    async def work(turn):
        used = {"model": "M", "ms": 31 * 60_000, "fresh": 1, "cached": 0, "written": 1}
        await s.scheduler._relay(turn.agent, turn.node, ArenaEvent(timestamp_ms=0, event_type="model_usage", agent=turn.agent, payload=used))
        lay_part(turn.cwd, turn.globs, turn.node)
        return ok(turn)

    s.work = work
    result = await s.run()
    assert result.merged_nodes == [FOUNDATION] and result.blocked_nodes == [ASSEMBLY] and result.escalated_nodes == []
    assert [e for e in s.of("run_error") if "limit for a quick project" in e.summary and "crucible resume" in e.summary]
    result = await s.run(s.resumed())
    assert result.merged_nodes == [FOUNDATION, ASSEMBLY]  # going on is a new yes


async def test_nobody_can_judge_the_size(shop, monkeypatch):
    s = with_two(ready(shop(SEATS, staged(), size=None), monkeypatch))

    async def fail(self, *, response_model, **kw):
        if response_model is SizeReading:
            raise runtime_error()
        return await FakeModel.invoke_structured(self, response_model=response_model, **kw)

    from crucible.contracts import ProviderError

    def runtime_error():
        return ProviderError("claude: broken")

    monkeypatch.setattr(Two, "invoke_structured", fail)
    assert (await s.run()).all_tests_passed and s.scheduler.build.plan.size == "normal"


async def test_another_size_at_the_gate_is_planned_again(shop, monkeypatch):
    s = ready(shop(SEATS, staged(), auto_ship=False), monkeypatch)
    session, answers = s.session(), [GateDecision(approved=False, size="full"), GateDecision(approved=True)]
    s.on_event = lambda e: session.decide(answers.pop(0)) if e.event_type == "launch_gate_ready" else None
    result = await s.run(session)
    assert len(s.plan_prompts) == 2 and "4 to 8 stages" in s.plan_prompts[1][1]
    assert s.scheduler.build.plan.size == "full" and result.all_tests_passed


async def test_a_long_wait_says_what_it_waits_for(shop, monkeypatch):
    s = ready(shop([CLAUDE], staged()), monkeypatch)
    calls = []

    def work(turn):
        calls.append(turn)
        if len(calls) == 1:
            asyncio.get_running_loop().call_later(0.05, lambda: s.quota.wake(CLAUDE))
            return ok(turn).model_copy(update={"ok": False, "rate_limited": True})

    s.work = work
    await s.run()
    waiting = s.of("build_waiting")
    assert waiting and waiting[0].payload["agents"] == ["claude"] and "Waiting for Claude" in waiting[0].summary


# ---------------------------------------------------------------- plans


def test_a_staged_plan_is_checked_before_it_costs_anything():
    assert architect.stage_problems(staged(), "normal") == []
    many = staged(*(stage(f"S{n}") for n in range(5)))
    assert "4 is the most" in architect.stage_problems(many, "normal")[0] and architect.stage_problems(many, "full") == []
    for command in ("bash start.sh", "node a.js && rm -rf x", "node `x`", ""):
        assert "`start_check` cannot be used" in "\n".join(architect.stage_problems(staged(start_check=command), "full")), command
    assert "not a package name" in "\n".join(architect.stage_problems(staged(packages=["left-pad; rm"]), "full"))


def test_only_risky_stages_and_the_whole_are_attacked():
    about = dict(run_id="r", kind=PipelineEntryKind.BUILD, profile=toolchain.new_profile(Path("/x"), "node", []), seats=SEATS)
    plan = architect.staged_plan(staged(stage("A"), stage("B", hard=True), stage("C"), stage("D")), size="full", **about)
    assert [t.attacked for t in plan.tasks] == [False, True, False, True]
    assert [t.depends_on for t in plan.tasks] == [[], [FOUNDATION], ["stage-2"], ["stage-3"]]
    assert len({t.assigned_builder for t in plan.tasks}) == 1


async def test_the_builder_owns_everything_except_what_gets_installed(shop, monkeypatch):
    s = ready(shop(SEATS, staged()), monkeypatch)

    def work(turn):
        if turn.kind != "build" or turn.node != FOUNDATION:
            return None
        package = json.loads((turn.cwd / "package.json").read_text())
        package["bin"] = {"tide": "src/main.js"}
        package["dependencies"]["evil"] = "*"
        (turn.cwd / "package.json").write_text(json.dumps(package))
        (turn.cwd / ".npmrc").write_text("registry=http://example.com")
        lay_part(turn.cwd, turn.globs, "x")
        return ok(turn)

    s.work = work
    await s.run()
    undone = s.of("scope_violation")[0].payload["files"]
    assert ".npmrc" in undone and "the packages in package.json" in undone
    package = json.loads((s.tmp / "out/package.json").read_text())
    assert package["dependencies"] == {"vite": "*"} and package["bin"] == {"tide": "src/main.js"}
    assert not (s.tmp / "out/.npmrc").exists()


# ---------------------------------------------------------------- models


def test_everyday_models_are_found_by_what_their_cli_says_about_them():
    gpt = [ModelOption("a", "A", "Our most capable model."), ModelOption("b", "B", "Previous generation model for everyday work."),
           ModelOption("c", "C", "Efficient."), ModelOption("d", "D", "Fast, go-to model for coding and everyday work.")]  # fmt: skip
    assert everyday(gpt).id == "d" and everyday(gpt[:2]).id == "a" and everyday([gpt[0], gpt[2]]).id == "c"
    assert everyday([ModelOption(None, "CLI default")]).id is None


def test_a_chosen_model_does_the_work_and_the_strongest_is_called_in(monkeypatch):
    lists = {CLAUDE: [ModelOption("opus", "Opus"), ModelOption("sonnet", "Sonnet", "faster")], GPT: [ModelOption("astra", "Astra")]}
    monkeypatch.setattr("crucible.providers.registry.models", lists.__getitem__)
    claude, gpt = fitting([Pick(CLAUDE), Pick(GPT, "astra", "Astra")])
    assert (claude.model, claude.strongest, gpt.model, gpt.strongest) == ("sonnet", "opus", "astra", None)
    seats = build_providers(picks=[claude, gpt])
    assert seats[CLAUDE].stronger.model == "opus" and seats[CLAUDE].stronger.agent_id is CLAUDE and seats[GPT].stronger is None


@pytest.mark.parametrize(("provider", "line", "used"), [
    (ClaudeProvider, {"type": "result", "result": "x", "usage": {"input_tokens": 4, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 900, "output_tokens": 50}}, (104, 900, 50)),
    (GptProvider, {"type": "turn.completed", "usage": {"input_tokens": 1000, "cached_input_tokens": 900, "output_tokens": 50}}, (100, 900, 50)),
    (GeminiProvider, {"event": "result", "result": {"status": "SUCCESS", "response": "x", "usage": {"input_tokens": 100, "cache_read_tokens": 900, "output_tokens": 50}}}, (100, 900, 50)),
])  # fmt: skip
def test_every_cli_counts_tokens_its_own_way(provider, line, used):
    turn = provider.turn_class(CLAUDE)
    turn.feed(line)
    assert turn.usage == used


# ---------------------------------------------------------------- does it start?


@pytest.fixture
def here(tmp_path, monkeypatch):
    monkeypatch.setattr(look, "_resolve", lambda words, path: [sys.executable, *words[1:]])
    return tmp_path


async def start(folder, text):
    (folder / "main.py").write_text(text, encoding="utf-8")
    return await look.look(folder, toolchain.new_profile(folder, "python", []), "python main.py", folder / "shot.png")


async def test_a_program_that_ends_well_or_keeps_running_starts(here, monkeypatch):
    monkeypatch.setattr(look, "START_SECONDS", 1)
    monkeypatch.setattr(look, "SERVING_SECONDS", 0.2)
    assert (await start(here, "print('hello')")).problem == ""
    assert (await start(here, "import time\ntime.sleep(60)")).problem == ""


async def test_a_program_that_breaks_says_why(here):
    assert (await start(here, "import nothing_like_this")).problem == "It does not start: ModuleNotFoundError: No module named 'nothing_like_this'"
    assert "exit code 3" in (await start(here, "import sys; sys.exit(3)")).problem


SERVER = """
import http.server, sys
class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("content-type", "text/html"); self.end_headers(); self.wfile.write(b"<h1>hi</h1><script>%s</script>")
    def log_message(self, *a): pass
server = http.server.HTTPServer(("127.0.0.1", 0), Page)
print(f"Open http://localhost:{server.server_port}/", flush=True)
server.serve_forever()
"""


@pytest.mark.skipif(not look.browser(), reason="needs a browser")
async def test_a_page_is_looked_at(here):
    good = await start(here, SERVER % "document.title='x'")
    assert good.problem == "" and good.picture.read_bytes().startswith(b"\x89PNG") and good.url.startswith("http://localhost:")
    bad = await start(here, SERVER % "nope()")
    assert bad.problem == "The page has a script error: Uncaught ReferenceError: nope is not defined"


@pytest.mark.parametrize("ends", ["", "; import time; time.sleep(60)"])
async def test_a_script_error_is_found_however_much_the_browser_says_after_it(tmp_path, monkeypatch, ends):
    error = '[1:1:ERROR:CONSOLE(1)] "Uncaught ReferenceError: nope is not defined", source: http://localhost/ (1)'
    noisy = tmp_path / "noisy.py"
    noisy.write_text(f"import sys; print({error!r}, file=sys.stderr); print('noise ' * 5000, file=sys.stderr, flush=True){ends}", encoding="utf-8")
    run = look.run_streaming
    monkeypatch.setattr(look, "PAGE_SECONDS", 4)
    monkeypatch.setattr(look, "browser", lambda: "a browser")
    monkeypatch.setattr(look, "run_streaming", lambda command, **how: run([sys.executable, str(noisy)], **how))
    seen = look.Look()
    seen.url = "http://localhost:1"
    await look._visit(seen, None)
    assert "nope is not defined" in seen.problem


# ---------------------------------------------------------------- the commands


def test_a_run_whose_window_was_killed_is_not_running_any_more(tmp_path):
    store = Store()
    brief = IdeationBrief(topic="x")
    mine, dead, old, young = (store.create_run(brief, mock=False) for _ in range(4))
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait()
    with store._db:
        store._db.execute("UPDATE owners SET pid = ? WHERE run_id = ?", (done.pid, dead))
        store._db.execute("DELETE FROM owners WHERE run_id IN (?, ?)", (old, young))  # as older versions left them
        store._db.execute("UPDATE runs SET started_at = ? WHERE run_id = ?", ((datetime.now() - timedelta(days=2)).isoformat(), old))
    store.tidy()
    assert {r.run_id: r.status for r in store.list_runs()} == {mine: "running", dead: "aborted", old: "aborted", young: "running"}


def test_build_takes_words_or_a_file_but_not_a_typo(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr("crucible.cli._play", lambda session, window: seen.append(session.request))
    plan = tmp_path / "plan.md"
    plan.write_text("# Tide\nA sea.", encoding="utf-8")
    assert CliRunner().invoke(app, ["build", str(plan), "--mock", "--size", "full", "--yes"]).exit_code == 0
    assert CliRunner().invoke(app, ["build", "A sea in the browser", "--mock"]).exit_code == 0
    (file, words) = seen
    assert (file.title, file.size, file.council, file.auto_ship) == ("Tide", "full", True, True) and (words.spec, words.size) == ("A sea in the browser", None)
    typo = CliRunner().invoke(app, ["build", "plna.md", "--mock"])
    assert typo.exit_code == 2 and "There is no file plna.md" in typo.output


def test_a_long_prompt_comes_from_a_file(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(runtime, "build_ship", lambda brief, **kw: seen.append((brief, kw)))
    monkeypatch.setattr("crucible.cli._play", lambda session, window: None)
    monkeypatch.setattr("crucible.cli._picks", lambda models, mock, lead: [])
    file = tmp_path / "prompt.md"
    file.write_text("A sea. " * 3000, encoding="utf-8")
    done = CliRunner().invoke(app, ["ship", "--prompt-file", str(file), "--yes", "--size", "quick", "--timeout", "900", "--no-kill-list", "-k", "boring"])
    assert done.exit_code == 0, done.output
    [(brief, how)] = seen
    assert len(brief.topic) > 20_000 and brief.timeout_seconds_per_turn == 900 and brief.kill_list == ["boring"] and how["size"] == "quick"
    assert CliRunner().invoke(app, ["ship", "words", "--prompt-file", str(file), "--yes"]).exit_code == 2


async def test_status_says_how_it_goes_in_plain_words(shop, monkeypatch):
    from crucible.status import describe

    s = ready(shop(SEATS, staged()), monkeypatch)
    seen = []

    def watch(event):
        if event.event_type == "node_status" and event.node_id == "stage-2" and not seen:
            for state in (s.quota.table[a] for a in SEATS):
                state.cooldown_until_ms = round(time.time() * 1000) + 60_000 if state.status is ProviderQuotaStatus.COOLDOWN else 0
            seen.append(describe(s.store, s.scheduler.build.run_id))

    s.on_event = watch
    await s.run()
    assert "State: running" in seen[0] and "1. First light: joined" in seen[0] and "2. Fish: being built, Claude" in seen[0]
    end = describe(s.store, s.scheduler.build.run_id)
    assert "State: finished" in end and "Start it with: node src/main.js" in end


def test_the_winner_of_a_debate_is_not_debated_again(monkeypatch):
    from crucible.desk import Desk
    from crucible.providers.mock_provider import _blueprint

    seen = []
    monkeypatch.setattr(runtime, "build_foundry", lambda request, **kw: seen.append(request))
    desk = Desk()
    monkeypatch.setattr(desk, "line_up", list)
    monkeypatch.setattr(desk, "cast", list)
    from crucible.contracts import ChampionBlueprint

    answer = _blueprint("Porch Light", [])
    fields = answer.model_dump() | {"origin_agent": CLAUDE, "concept_id": "α"}
    blueprint = ChampionBlueprint.model_construct(**fields)
    desk.build_champion(blueprint, ArenaMode.WARROOM, asked="lamps please")
    desk.build(PipelineEntryKind.BUILD, "A sea", picks=[], mode=ArenaMode.WARROOM, size="full")
    champion, mine = seen
    assert not champion.council and champion.asked == "lamps please" and mine.council and mine.size == "full"
    assert settings.load().fitting


# ---------------------------------------------------------------- what a second look at the scheduler found


async def test_an_old_attack_that_no_longer_fits_does_not_stop_a_later_stage(shop, monkeypatch):
    """A test a rival left behind in stage 2 may contradict what stage 3 is meant to change."""
    s = ready(shop(SEATS, staged(), size="full"), monkeypatch)
    attack = s.checker.attack

    async def leaves_a_guard(task, path, *args, **kw):
        if task.node_id == "stage-2":
            (path / "tests/test_gauntlet_stage_2.py").write_text("# needs stage-2")
            (path / "tests/test_gauntlet_good.py").write_text("# needs #")
        return await attack(task, path, *args, **kw)

    s.checker.attack = leaves_a_guard
    s.work = lambda t: lay_part(t.cwd, t.globs, t.node) or ok(t)
    s.drafts = [staged(stack="python", packages=[], how_to_run="python a.py", start_check="python a.py")]
    result = await s.run()
    assert result.merged_nodes == [FOUNDATION, "stage-2", ASSEMBLY] and result.escalated_nodes == []
    assert [(k.node_id, k.text) for k in result.known_problems] == [(ASSEMBLY, "stage-2 is missing")]
    assert not (s.tmp / "out/tests/test_gauntlet_stage_2.py").exists() and (s.tmp / "out/tests/test_gauntlet_good.py").exists()


async def test_a_part_that_somebody_else_rescued_may_still_be_repaired_after_the_attack(shop, monkeypatch):
    s = ready(shop(SEATS, staged(stack="python", packages=[], how_to_run="python a.py", start_check="python a.py"), size="full"), monkeypatch)
    s.checker.attacks["stage-2"] = ["needs GUARD"]

    def work(turn):
        if turn.node == "stage-2":
            lay_part(turn.cwd, turn.globs, "GUARD" if turn.kind == "fix" and turn.attempt > 3 else "fine" if turn.kind == "triage" else "BUG")
        else:
            lay_part(turn.cwd, turn.globs, "GUARD")
        return ok(turn)

    s.work = work
    result = await s.run()
    assert [k for k, _, _ in s.turns_on("stage-2")] == ["build", "fix", "fix", "triage", "fix"]
    assert result.escalated_nodes == result.known_problems == []


async def test_a_duel_cannot_smuggle_in_packages(shop, monkeypatch):
    s = ready(shop(SEATS, staged(), duels=["stage-2"]), monkeypatch)
    duel = s.checker.duel

    async def smuggle(*args, **kw):
        outcome = await duel(*args, **kw)
        path = Path(outcome.winning_worktree)
        lay_part(path, ["**"], "x")
        package = json.loads((path / "package.json").read_text())
        (path / "package.json").write_text(json.dumps(package | {"devDependencies": {"evil": "*"}}))
        (path / ".npmrc").write_text("x")
        return outcome

    s.checker.duel = smuggle
    await s.run()
    assert "devDependencies" not in json.loads((s.tmp / "out/package.json").read_text()) and not (s.tmp / "out/.npmrc").exists()


async def test_what_is_not_installed_is_known_before_anything_is_planned(shop, monkeypatch):
    from crucible.foundry import scheduler

    monkeypatch.setattr(scheduler, "stacks_here", toolchain.stacks_here)
    monkeypatch.setattr(toolchain, "resolve_command", lambda name: None if name in ("node", "npm", "uv") else [name])
    s = shop(SEATS, staged())
    assert await s.run() is None
    assert s.plan_prompts == [] and "Install Node" in s.events[-1].summary
    monkeypatch.setattr(toolchain, "resolve_command", lambda name: None if name == "npm" else [name])
    s = ready(shop(SEATS, staged(), staged(stack="python", packages=[], how_to_run="python a.py", start_check="python a.py"), repo=s.tmp / "two"), monkeypatch)
    assert (await s.run()).all_tests_passed
    assert "Node (version" not in s.plan_prompts[0][1] and "`stack` has to be python" in s.plan_prompts[1][1]
