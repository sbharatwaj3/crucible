"""How a run is doing, for whoever cannot see its window: a person in another terminal, or a program that watches it."""

from __future__ import annotations

from datetime import datetime

from .contracts import AGENT_NAMES, STATUS_WORDS, ArenaEvent, NodeStatus
from .engine.store import Store
from .foundry.checkpoints import Build, Checkpoints
from .foundry.sizes import scale

_WORDS = {"running": "running", "completed": "finished", "failed": "failed", "aborted": "stopped before it was finished"}


def describe(store: Store, run_id: str) -> str:
    run = next(r for r in store.list_runs() if r.run_id == run_id)
    events = store.load_events(run_id)
    build = Checkpoints(store).load_build(run_id)
    lines = [run.topic.strip().splitlines()[0][:100], f"State: {_WORDS[run.status]}"]
    if events:
        # The clock of a run stands still between a stop and going on, so count from where it last started.
        start = next((e for e in reversed(events) if e.event_type == "build_started" and "at_ms" in e.payload), None)
        began = start.payload["at_ms"] / 1000 if start else datetime.fromisoformat(run.started_at).timestamp()
        ago = datetime.now().timestamp() - began - (events[-1].timestamp_ms - (start.timestamp_ms if start else 0)) / 1000
        if run.status == "running":
            lines.append(f"Last sign of life: {max(0, round(ago / 60))} minutes ago")
    if build or any(e.event_type == "build_started" for e in events):
        lines += _build(build, events, run.status == "running")
    elif rounds := [e for e in events if e.event_type == "round_started"]:
        lines.append(f"Round {rounds[-1].payload['index']} of 5: {rounds[-1].payload['title']}")
    if run.champion:
        lines.append(f"Winner: {run.champion}")
    if used := [e.payload for e in events if e.event_type == "model_usage"]:
        new, again = sum(u["fresh"] + u["written"] for u in used), sum(u["cached"] for u in used)
        lines.append(f"Used so far: {len(used)} turns, {sum(u['ms'] for u in used) / 60_000:.0f} minutes of work, {new:,} new tokens, {again:,} read again")
    problems = [e.summary for e in events if e.event_type == "run_error"][-3:]
    lines += [f"Problem: {p}" for p in problems]
    if run.status != "running" and build and build.phase != "done":
        lines.append(f"Go on with: crucible resume {run_id}")
    return "\n".join(lines)


def _build(build: Build | None, events: list[ArenaEvent], running: bool) -> list[str]:
    if not build or not build.plan:
        return ["The plan is being drawn up."] if running else ["It stopped before there was a plan."]
    lines = [f"Folder: {build.plan.repo.root_path}"]
    if running and events and (waits := next((e for e in reversed(events) if e.event_type in ("build_waiting", "node_status")), None)):
        if waits.event_type == "build_waiting":
            lines.append(waits.summary)
    for n, task in enumerate(build.plan.tasks, 1):
        who = f", {AGENT_NAMES[task.assigned_builder]}" if task.status not in (NodeStatus.PENDING, NodeStatus.MERGED, NodeStatus.FAILED) else ""
        lines.append(f"  {n}. {task.title}: {STATUS_WORDS[task.status]}{who}")
    now = max((n for n, e in enumerate(events) if e.event_type == "build_started"), default=0)  # going on starts the count anew
    used = sum(e.payload["ms"] for e in events[now:] if e.event_type == "model_usage") / 60_000
    whole = sum(s.ms for s in build.spent) / 60_000
    size = f" of {scale(build.plan.size).minutes} for a {build.plan.size} project" if build.plan.size else ""
    before = f" since the last start, {whole:.0f} in all" if whole - used >= 1 else ""
    lines.append(f"The models have worked {used:.0f} minutes{size}{before}.")
    lines += [f"Known problem: {k.text}" for k in build.known if not k.minor]
    if build.phase == "done" and build.how_to_run:
        lines.append(f"Start it with: {build.how_to_run}")
    return lines
