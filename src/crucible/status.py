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
        began = datetime.fromisoformat(run.started_at).timestamp()
        ago = (datetime.now().timestamp() - began) - events[-1].timestamp_ms / 1000
        if run.status == "running":
            lines.append(f"Last sign of life: {max(0, round(ago / 60))} minutes ago")
    if build:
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
        lines.append(f"Go on with: warroom resume {run_id}")
    return "\n".join(lines)


def _build(build: Build, events: list[ArenaEvent], running: bool) -> list[str]:
    if not build.plan:
        return ["The plan is being drawn up."] if running else ["It stopped before there was a plan."]
    lines = [f"Folder: {build.plan.repo.root_path}"]
    if running and events and (waits := next((e for e in reversed(events) if e.event_type in ("build_waiting", "node_status")), None)):
        if waits.event_type == "build_waiting":
            lines.append(waits.summary)
    for n, task in enumerate(build.plan.tasks, 1):
        who = f", {AGENT_NAMES[task.assigned_builder]}" if task.status not in (NodeStatus.PENDING, NodeStatus.MERGED, NodeStatus.FAILED) else ""
        lines.append(f"  {n}. {task.title}: {STATUS_WORDS[task.status]}{who}")
    used = sum(s.ms for s in build.spent) / 60_000
    size = f" of {scale(build.plan.size).minutes} for a {build.plan.size} project" if build.plan.size else ""
    lines.append(f"The models have worked {used:.0f} minutes{size}.")
    lines += [f"Known problem: {k.text}" for k in build.known if not k.minor]
    if build.phase == "done" and build.how_to_run:
        lines.append(f"Start it with: {build.how_to_run}")
    return lines
