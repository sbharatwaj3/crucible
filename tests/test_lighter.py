"""A build that costs less and wastes less: one attack with a time limit, taking turns, outages, stuck programs."""

import asyncio
import json
import sys
from pathlib import Path

import pytest
from test_stages import ready, stage, staged
from test_v2_foundry import CLAUDE, GEMINI, GPT, SEATS, shop, stop_when  # noqa: F401  (shop is a fixture)
from test_v2_git_gauntlet import HIT, Folder, Model, engine, profile_for, workbench, write

from crucible import settings
from crucible.contracts import (
    ASSEMBLY,
    FOUNDATION,
    AgentId,
    ArenaEvent,
    GateDecision,
    PipelineEntryKind,
    ProviderQuotaStatus,
    Spent,
    WorkspaceTurnResult,
)
from crucible.foundry import architect, net, report, sizes, toolchain
from crucible.prompts.attack import attack_prompt
from crucible.providers import base
from crucible.providers.claude_cli import ClaudeTurn
from crucible.status import _build, describe

# ruff: noqa: F811


def plan_for(size, run_id="r", seats=SEATS, *stages):
    stages = stages or (stage("A", hard=True), stage("B"), stage("C"))
    about = dict(kind=PipelineEntryKind.BUILD, profile=toolchain.new_profile(Path("/x"), "node", []))
    return architect.staged_plan(staged(*stages), run_id=run_id, size=size, seats=seats, **about)


# ---------------------------------------------------------------- one attack, taking turns


def test_only_a_large_project_has_its_hard_stages_attacked_too():
    assert [t.attacked for t in plan_for("quick").tasks] == [False, False, True]
    assert [t.attacked for t in plan_for("normal").tasks] == [False, False, True]
    assert [t.attacked for t in plan_for("full").tasks] == [True, False, True]


def test_attacks_go_round_among_the_rivals():
    last = {plan_for("normal", f"run-{n}").tasks[-1].assigned_reviewer for n in range(20)}
    assert last == {GEMINI, GPT}  # not the same one in every build
    tasks = plan_for("full").tasks
    assert tasks[0].assigned_reviewer != tasks[-1].assigned_reviewer  # nor twice in one
    assert all(t.assigned_reviewer != t.assigned_builder for t in tasks)
    alone = plan_for("normal", "r", [CLAUDE])
    assert alone.tasks[-1].assigned_reviewer == CLAUDE


def test_an_attack_has_its_own_limit_and_is_told():
    assert [sizes.scale(s).attack for s in ("quick", "normal", "full")] == [300, 420, 900]
    task = plan_for("normal").tasks[-1]
    assert "about 6 minutes" in attack_prompt(task, file="tests/a.test.js", command=["node"], minutes=6)
    assert "## Your time" not in attack_prompt(task, file="tests/a.test.js", command=["node"])


async def attack_that(tmp_path, turn, **options):
    path, seen = workbench(tmp_path), []

    class Timed(Model):
        async def invoke_workspace(self, **how):
            seen.append(how["timeout_seconds"])
            return await super().invoke_workspace(**how)

    from test_v2_git_gauntlet import TASK, Events

    model = Timed(AgentId.GPT, attack=turn)
    verdict, result = await engine(Folder(path), **options).attack(TASK, path, profile_for(path), model, attempt=1, directives=[], emit=Events())
    return verdict, result, model, seen


async def test_what_an_attack_has_shown_when_its_time_is_up_counts(tmp_path):
    def cut_off(cwd, files):
        write(cwd, {files[0]: HIT, "calc.py": "half"})
        return {"ok": False, "error_message": "agy: timed out after 420s"}

    verdict, result, model, seen = await attack_that(tmp_path, cut_off, attack_timeout=420)
    assert result.ok and verdict.reviewed and len(verdict.proven_failures) == 1
    assert seen == [420] and "about 6 minutes" in model.seen[0]["prompt"]
    assert "abs" in (tmp_path / "part/calc.py").read_text("utf-8")  # its own changes are put back as ever


async def test_a_rival_that_brings_nothing_in_time_is_not_replaced_by_another(shop, monkeypatch):
    s = ready(shop(SEATS, staged(stage("A"), stage("B"))), monkeypatch)
    now = [0.0]
    monkeypatch.setattr("crucible.foundry.scheduler.monotonic", lambda: now[0])
    asked = []

    async def attack(task, path, profile, reviewer, *, attempt, directives, emit):
        from crucible.contracts import GauntletVerdict

        asked.append(reviewer.agent_id)
        now[0] += 420
        turn = WorkspaceTurnResult(agent=reviewer.agent_id, ok=False, error_message="timed out after 420s")
        return GauntletVerdict(node_id=task.node_id, builder=task.assigned_builder, reviewer=reviewer.agent_id, attempt=1, passed=False, reviewed=False), turn

    s.checker.attack = attack
    result = await s.run()
    assert len(asked) == 1 and result.merged_nodes == [FOUNDATION, ASSEMBLY] and result.unreviewed_nodes == [ASSEMBLY]


async def test_a_resumed_stage_is_not_attacked_again(shop, monkeypatch):
    s = ready(shop(SEATS, staged(stage("A"), stage("B"))), monkeypatch)
    s.checker.attacks[ASSEMBLY] = ["needs fix"]
    repairing = asyncio.Event()

    async def work(turn):
        if s.checker.asked and not repairing.is_set():  # the window is closed in the middle of the repair
            repairing.set()
            await asyncio.Event().wait()

    s.work = work
    await stop_when(s, repairing.is_set)
    assert len(s.checker.asked) == 1
    result = await s.run(s.resumed())
    assert len(s.checker.asked) == 1 and result.merged_nodes == [FOUNDATION, ASSEMBLY]


async def test_the_demo_keeps_the_size_of_its_script(tmp_path):
    from crucible import runtime
    from crucible.foundry.scheduler import BuildRequest

    request = BuildRequest(entry_kind=PipelineEntryKind.BUILD, title="demo", spec="demo", repo=tmp_path / "out", mock=True, size="normal")
    session, plans = runtime.build_foundry(request, speed=0), []

    async def on_event(event):
        if event.event_type == "plan_created":
            plans.append(event.payload["plan"])
        elif event.event_type == "launch_gate_ready":
            await session.decide(GateDecision(approved=False))

    await session.run(on_event)
    assert plans[0]["size"] == "full" and len(plans[0]["tasks"]) == 6


# ---------------------------------------------------------------- the internet goes away


@pytest.fixture
def cable(monkeypatch):
    """Pull it with `cable.append(n)`: the next n looks find nothing."""
    out: list[int] = []

    async def online():
        if out and out[0] > 0:
            out[0] -= 1
            return False
        return True

    async def no_pause(_seconds):
        return None

    monkeypatch.setattr(net, "online", online)
    monkeypatch.setattr(net, "pause", no_pause)
    return out


async def test_an_outage_is_waited_out_and_nobody_is_blamed(shop, monkeypatch, cable):
    s = ready(shop(SEATS, staged(stage("A"), stage("B")), mock=False), monkeypatch)

    def work(turn):
        if len(s.turns) == 1:
            cable.append(4)
            return WorkspaceTurnResult(agent=turn.agent, ok=False, auth_error=True, error_message="agy: authentication failed or timed out", duration_ms=9)
        return None

    s.work = work
    result = await s.run()
    assert [t.agent for t in s.turns] == [CLAUDE] * 3  # the same model tries again
    assert result.merged_nodes == [FOUNDATION, ASSEMBLY]
    assert all(state.status is not ProviderQuotaStatus.OFFLINE for state in s.quota.states())
    (waited,) = s.of("build_waiting")
    assert "No internet" in waited.summary and waited.payload == {"agents": [], "until_ms": 0}
    back = [e for e in s.of("node_status") if e.payload["status"] == "BUILDING"]
    assert len(back) == 3 and all(e.payload["bounce"] == 0 for e in back)  # and the screen is told that it goes on


async def test_an_outage_during_an_attack_does_not_cost_the_rival_its_turn(shop, monkeypatch, cable):
    s = ready(shop(SEATS, staged(stage("A"), stage("B")), mock=False), monkeypatch)
    attack, tries = s.checker.attack, []

    async def cut(task, path, profile, reviewer, **how):
        verdict, turn = await attack(task, path, profile, reviewer, **how)
        tries.append(reviewer.agent_id)
        if len(tries) == 1:
            cable.append(2)
            turn = turn.model_copy(update={"ok": False, "error_message": "codex: workspace routing discovery failed"})
        return verdict, turn

    s.checker.attack = cut
    result = await s.run()
    assert len(tries) == 2 and tries[0] == tries[1] and result.unreviewed_nodes == []


async def test_a_failure_with_the_internet_there_counts_as_before(shop, monkeypatch, cable):
    s = ready(shop(SEATS, staged(stage("A"), stage("B")), mock=False), monkeypatch)
    s.work = lambda turn: WorkspaceTurnResult(agent=turn.agent, ok=False, error_message="it broke") if len(s.turns) == 1 else None
    await s.run()
    assert s.turns[0].agent != s.turns[1].agent and not s.of("build_waiting")


async def test_a_network_that_was_never_seen_is_not_waited_for(shop, monkeypatch, cable):
    """Behind some company networks our own look never gets through, although the models work."""
    cable.append(10_000)
    s = ready(shop(SEATS, staged(stage("A"), stage("B")), mock=False), monkeypatch)
    s.work = lambda turn: WorkspaceTurnResult(agent=turn.agent, ok=False, error_message="it broke") if len(s.turns) == 1 else None
    assert (await s.run()).merged_nodes == [FOUNDATION, ASSEMBLY] and not s.of("build_waiting")


# ---------------------------------------------------------------- a program that does not end


async def test_a_cli_that_has_answered_is_not_waited_for_for_ever(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "LINGER", 0.3)
    code = "import subprocess, sys, time\nprint('answer', flush=True)\nsubprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\ntime.sleep(60)"
    got = []

    async def keep(line):
        got.append(line)

    started = asyncio.get_running_loop().time()
    res = await base.run_streaming([sys.executable, "-c", code], stdin="", env=base.child_env(), cwd=tmp_path, timeout=30, on_line=keep,
                                   finished=lambda: bool(got))  # fmt: skip
    assert got == ["answer"] and res.returncode == 0 and asyncio.get_running_loop().time() - started < 15


def test_claude_leaves_nothing_running_behind_its_back():
    assert base.child_env()["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] == "1"


def test_every_answer_of_a_turn_is_counted_and_work_after_one_means_it_goes_on(tmp_path):
    turn = ClaudeTurn(AgentId.CLAUDE, tmp_path)
    first = {"type": "result", "result": "Done.", "usage": {"input_tokens": 5, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 100, "output_tokens": 7000}}
    turn.feed(first)
    assert turn.ended
    turn.feed({"type": "assistant", "message": {"content": []}})
    assert not turn.ended
    turn.feed(first | {"usage": {"input_tokens": 1, "output_tokens": 84}})
    assert turn.ended and turn.usage == (16, 100, 7084)


# ---------------------------------------------------------------- what people read


async def test_status_speaks_while_planning_and_counts_from_the_last_start(shop, monkeypatch):
    s = ready(shop(SEATS, staged(stage("A"), stage("B"))), monkeypatch)
    seen = []

    async def look(event):
        if event.event_type == "agent_state" and not seen:
            seen.append(describe(s.store, s.scheduler._run_id))

    s.on_event = look
    result = await s.run()
    assert "The plan is being drawn up." in seen[0]
    began = s.of("build_started")[0].payload["at_ms"]
    assert began > 1_700_000_000_000
    assert "worked 0 minutes of 90 for a normal project." in describe(s.store, result.run_id)
    build = s.scheduler.build
    build.spent = [Spent(agent=CLAUDE, model="Opus", ms=103 * 60_000)]

    def told(kind, **payload):
        return ArenaEvent(seq=1, timestamp_ms=0, event_type=kind, payload=payload)

    events = [told("build_started"), told("model_usage", ms=58 * 60_000), told("build_started"), told("model_usage", ms=45 * 60_000)]
    assert "worked 45 minutes of 90 for a normal project since the last start, 103 in all." in "\n".join(_build(build, events, False))


def test_the_report_only_names_what_is_there(tmp_path):
    from crucible.contracts import KnownProblem

    minor, real = KnownProblem(node_id="x", text="a", minor=True), KnownProblem(node_id="x", text="b")
    assert "known_problems" not in report.known_words([minor]) and "known_problems" in report.known_words([minor, real])


async def test_the_report_points_to_the_readme_of_the_program(shop, monkeypatch):
    s = ready(shop(SEATS, staged(stage("A"), stage("B"))), monkeypatch)
    result = await s.run()
    folder = Path(s.store.load_events(result.run_id)[-1].payload["export_dir"])
    assert "README.md" not in (folder / "BUILD_DEBRIEF.md").read_text(encoding="utf-8")
    (Path(result.output_repo_path) / "README.md").write_text("# Tide", encoding="utf-8")
    assert "how to set up a command of its own" in report._debrief_text(s.scheduler.build, result, folder)


def test_settings_from_before_still_load(tmp_path):
    settings._path().parent.mkdir(parents=True, exist_ok=True)
    settings._path().write_text(json.dumps({"mode": "warroom"}), encoding="utf-8")
    assert settings.load().motion == "auto"
