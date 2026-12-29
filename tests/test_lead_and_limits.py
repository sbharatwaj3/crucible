"""Who leads, how much of its limit each model has left, and what follows from it."""

import json
from datetime import datetime, timedelta

import pytest
from test_engine import Arena
from typer.testing import CliRunner

from crucible import cli, runtime, settings
from crucible.contracts import (
    FAMILIES,
    AgentId,
    ArenaEvent,
    ArenaMode,
    IdeationBrief,
    PipelineEntryKind,
    ProviderError,
    RepoProfile,
    RoundKind,
    Spent,
    StagedDraft,
)
from crucible.engine.store import Store
from crucible.foundry import architect
from crucible.providers import usage
from crucible.share import Room, lean, share_line, shares

CLAUDE, GEMINI, GPT = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
real_rooms = usage.rooms  # conftest takes it away from every test
LOW = {CLAUDE: Room(0.1), GEMINI: Room(0.9), GPT: Room(0.8)}
LIMIT = ProviderError("claude: You've hit your usage limit. Resets 8pm")


# --- what is left -----------------------------------------------------------------------------------


def test_each_cli_says_what_is_left_of_its_tightest_limit():
    assert usage.read_claude("Current session: 26% used · resets 8pm\nCurrent week (all models): 83% used · x") == pytest.approx(0.17)
    assert usage.read_claude("Sorry, I do not know that command") is None
    buckets = [{"remaining_fraction": 0.97}, {"remaining_fraction": 1}]
    assert usage.read_gemini({"command": {"data": {"groups": [{"name": "Gemini Models", "buckets": buckets}]}}}) == 0.97
    later = datetime.now().timestamp() + 999
    week, day = {"usedPercent": 15, "resetsAt": later}, {"usedPercent": 90, "resetsAt": 1}  # one that has ended counts for nothing
    assert usage.read_gpt({"rateLimits": {"primary": day, "secondary": week}}) == 0.85


async def test_what_a_cli_does_not_say_is_counted_against_a_budget(monkeypatch):
    async def silent():
        raise FileNotFoundError("claude")

    async def says():
        return 0.7

    monkeypatch.setattr(usage, "_ASK", {CLAUDE: silent, GEMINI: silent, GPT: says})
    store = Store()
    for mock, days in ((False, 1), (True, 1), (False, 9)):
        run = store.create_run(IdeationBrief(topic="x"), mock=mock)
        used = {"model": "", "ms": 1, "fresh": 200, "cached": 9999, "written": 50}
        store.append_event(run, ArenaEvent(seq=1, timestamp_ms=0, event_type="model_usage", agent=AgentId("claude-2"), payload=used))
        when = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
        store._db.execute("UPDATE runs SET started_at = ? WHERE run_id = ?", (when, run))
    store._db.commit()
    store.close()
    found = await real_rooms(FAMILIES, {CLAUDE: 1000, GPT: 1})
    assert found == {CLAUDE: Room(0.75, counted=True), GPT: Room(0.7)}  # and nobody knows about Gemini


# --- the settings -----------------------------------------------------------------------------------


def test_claude_leads_until_the_settings_say_otherwise():
    assert settings.load().lead is CLAUDE
    settings._path().parent.mkdir(parents=True, exist_ok=True)
    settings._path().write_text(json.dumps({"lead": "gpt", "budgets": {"gemini": 5000}}), encoding="utf-8")
    assert settings.load().lead is GPT and settings.load().budgets == {GEMINI: 5000}


def test_one_bad_entry_does_not_cost_the_others():
    settings._path().parent.mkdir(parents=True, exist_ok=True)
    settings._path().write_text(json.dumps({"lead": "chatgpt", "budgets": {"gemini": -1}, "folder": "C:/x"}), encoding="utf-8")
    assert settings.load() == settings.Settings(folder="C:/x")


# --- who gets the work ------------------------------------------------------------------------------


def test_a_job_moves_only_to_somebody_with_clearly_more_room():
    assert lean(CLAUDE, FAMILIES, {}) is CLAUDE
    assert lean(CLAUDE, FAMILIES, {CLAUDE: Room(0.6), GEMINI: Room(0.9)}) is CLAUDE
    assert lean(CLAUDE, FAMILIES, {GEMINI: Room(1.0)}) is CLAUDE  # nothing is known about Claude
    assert lean(CLAUDE, FAMILIES, LOW) is GEMINI
    assert lean(CLAUDE, FAMILIES, LOW, {GEMINI: 2}) is GPT  # it has had its part


def stages(rooms=None, lead=CLAUDE, size="normal"):
    stage = {"title": "T", "instructions": "i", "acceptance_checks": ["c"], "blurb": "b", "hard": True}
    draft = StagedDraft.model_construct(
        project_name="p", summary="s", design="d", packages=[], start_check="", how_to_run="",
        stages=[type("S", (), stage)() for _ in range(3)],
    )  # fmt: skip
    profile = RepoProfile.model_construct(is_existing_repo=False)
    return architect.staged_plan(
        draft, run_id="r", kind=PipelineEntryKind.BUILD, profile=profile, seats=list(FAMILIES), size=size, lead=lead, rooms=rooms
    ).tasks


def test_the_builder_is_whoever_has_room_and_everybody_gets_work():
    assert {t.assigned_builder for t in stages()} == {CLAUDE}
    tasks = stages(LOW)  # Claude leads, so it draws the plan; Gemini builds; GPT attacks
    assert {t.assigned_builder for t in tasks} == {GEMINI} and tasks[-1].assigned_reviewer is GPT
    tasks = stages(lead=GPT)  # GPT leads, Claude builds as always
    assert {t.assigned_builder for t in tasks} == {CLAUDE} and tasks[-1].assigned_reviewer is GEMINI


# --- a debate ---------------------------------------------------------------------------------------


@pytest.fixture
def store(tmp_path):
    with_store = Store(tmp_path / "t.db")
    yield with_store
    with_store.close()


async def test_a_limit_in_the_middle_of_a_debate_hands_the_work_on(store, tmp_path):
    a = Arena(store, tmp_path, claude={"script": {RoundKind.MUTATE_OR_KILL: LIMIT}})
    a.engine._rooms = LOW
    await a.run()
    assert a.engine.result
    assert a.engine.result.stand_ins == ["Gemini does the work of Claude in round 3"]
    assert len(a.providers[GEMINI].prompts[RoundKind.MUTATE_OR_KILL]) == 2
    assert not any("kept as pitched" in step for c in a.engine.concepts for step in c.mutation_log)


async def test_with_two_models_the_other_one_plays_on_alone(store, tmp_path):
    out = dict.fromkeys(RoundKind, LIMIT)
    a = await Arena(store, tmp_path, agents=(CLAUDE, GPT), claude={"script": out}).run()
    assert a.engine.result and a.engine.result.written_by is GPT
    assert len(a.providers[CLAUDE].prompts[RoundKind.DIVERGE]) == 1  # not asked again
    assert not a.providers[CLAUDE].prompts[RoundKind.RED_TEAM]


async def test_nobody_judges_in_the_name_of_a_rival_while_two_are_left(store, tmp_path):
    a = await Arena(store, tmp_path, claude={"script": {RoundKind.BLIND_FINALS: LIMIT}}).run()
    assert len(a.engine.result.ballots) == 2 and not a.engine.result.stand_ins


# --- the flag, and the shares at the end ------------------------------------------------------------


def test_shares_are_parts_of_the_working_time():
    spent = [Spent(agent=CLAUDE, model="a", ms=10), Spent(agent=GPT, ms=60), Spent(agent=CLAUDE, model="b", ms=30)]
    assert shares(spent) == {GPT: 0.6, CLAUDE: 0.4} and share_line(spent) == "GPT 60%, Claude 40%"
    assert shares([]) == {}


@pytest.mark.parametrize("args", [["run", "x", "--lead", "gpt"], ["--lead", "gpt", "run", "x"]])
def test_the_lead_reads_the_prompt_and_the_run_ends_with_the_shares(args):
    said = CliRunner().invoke(cli.app, [*args, "--headless", "--mock", "--speed", "0"])
    assert said.exit_code == 0, said.output
    assert "GPT    read your prompt as" in said.output and "Share of the work: " in said.output
    spent = Store().load_result(Store().resolve_run_id("latest")).spent
    assert {s.agent for s in spent} == set(FAMILIES)


def test_a_lead_that_does_not_take_part_is_refused():
    said = CliRunner().invoke(cli.app, ["run", "x", "--headless", "--mock", "--lead", "gpt", "--models", "claude,gemini"])
    assert said.exit_code == 2 and "can only lead if it takes part" in said.output


async def test_no_use_is_told_before_the_masks_are_off(tmp_path):
    session, events = runtime.build_session(runtime.demo_brief(ArenaMode.WARROOM), mock=True, speed=0, runs_dir=tmp_path), []

    async def on_event(event):
        events.append(event)

    await session.run(on_event)
    kinds = [e.event_type for e in events]
    last_round = max(i for i, kind in enumerate(kinds) if kind == "round_started")
    assert "model_usage" not in kinds[last_round : kinds.index("champion_unmasked")]
    assert "model_usage" in kinds[kinds.index("champion_unmasked") :]


async def test_the_lead_plans_the_build(tmp_path):
    request = runtime.BuildRequest(entry_kind=PipelineEntryKind.BUILD, title="t", spec="s", repo=tmp_path / "p", mock=True, auto_ship=True, lead=GEMINI)
    build, planner = runtime.build_foundry(request, speed=0), []

    async def on_event(event):
        if event.event_type == "plan_created":
            planner.append(event.agent)

    await build.run(on_event)
    assert planner == [GEMINI]
    assert set(shares(build.result.spent)) == set(FAMILIES)
