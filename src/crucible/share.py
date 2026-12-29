"""How the work is shared out: who has room left for more of it, and who did how much of it in the end."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .contracts import AGENT_NAMES, AgentId, Spent

LEAN = 0.35  # so much more of its limit somebody else must have left to get a job that is not theirs by nature
JOB = 0.15  # what one job counts for, so that whoever has the most room does not get everything
UNKNOWN = 0.5  # what a model counts for that nobody knows anything about


@dataclass(frozen=True)
class Room:
    left: float  # 0..1, of whichever of its limits is tightest
    counted: bool = False  # by us, against a budget from the settings

    def __str__(self) -> str:
        return f"{self.left:.0%}" + (" of your budget" if self.counted else "")


type Rooms = Mapping[AgentId, Room]  # by family; whoever is missing is unknown


def spare(agent: AgentId, rooms: Rooms, jobs: int = 0) -> float:
    room = rooms.get(agent.family)
    return (room.left if room else UNKNOWN) - JOB * jobs


def lean(usual: AgentId, others: Iterable[AgentId], rooms: Rooms, jobs: Mapping[AgentId, int] | None = None) -> AgentId:
    """Who should do what is normally `usual`'s job: the same, unless somebody else clearly has more room."""
    if usual.family not in rooms:
        return usual
    jobs = jobs or {}
    best = max((a for a in others if a.family in rooms), key=lambda a: spare(a, rooms, jobs.get(a, 0)), default=usual)
    ahead = spare(best, rooms, jobs.get(best, 0)) - spare(usual, rooms, jobs.get(usual, 0))
    return best if ahead > LEAN else usual


def told(lead: AgentId, rooms: Rooms, seats: Iterable[AgentId]) -> dict[str, Any]:
    """The `limits_read` event."""
    families = dict.fromkeys(a.family for a in seats)
    left = ", ".join(f"{AGENT_NAMES[f]} {rooms.get(f, 'does not say')}" for f in families)
    payload = {"lead": lead.value, "left": {f.value: rooms[f].left for f in families if f in rooms},
               "counted": [f.value for f in families if f in rooms and rooms[f].counted]}  # fmt: skip
    return {"summary": f"{AGENT_NAMES[lead]} leads. Left of the limits: {left}.", "payload": payload}


def tally(spent: list[Spent], agent: AgentId, used: Mapping[str, Any]) -> None:
    """Add one `model_usage` payload to the row of its model."""
    row = next((s for s in spent if (s.agent, s.model) == (agent, used["model"])), None)
    if not row:
        spent.append(row := Spent(agent=agent, model=used["model"]))
    row.turns += 1
    for name in ("ms", "fresh", "cached", "written"):
        setattr(row, name, getattr(row, name) + used[name])


def shares(spent: Iterable[Spent]) -> dict[AgentId, float]:
    """Each model's part of the working time, the biggest first: the one thing every CLI can be measured by."""
    time: dict[AgentId, int] = {}
    for s in spent:
        time[s.agent] = time.get(s.agent, 0) + s.ms
    whole = sum(time.values())
    return {a: ms / whole for a, ms in sorted(time.items(), key=lambda kv: -kv[1])} if whole else {}


def share_line(spent: Iterable[Spent]) -> str:
    return ", ".join(f"{AGENT_NAMES[a]} {part:.0%}" for a, part in shares(spent).items())
