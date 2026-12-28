"""How much a project is worth: how many stages, which jobs get the strongest model, and when it is enough."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from crucible.contracts import Size

Job = Literal["plan", "simple", "hard", "repair", "attack"]


@dataclass(frozen=True)
class Scale:
    stages: str  # as the architect is told
    most: int
    minutes: int  # of models working, before it stops and asks. shortcut: a guess, set it from recorded builds
    turn: int  # seconds a model gets for one piece of work
    attack: int  # seconds a rival gets to look for bugs; what it has written by then counts
    steps: int  # tool calls in one turn; only Claude's CLI takes a limit
    strong: frozenset[Job]  # who gets the strongest model; everybody else the everyday one
    council: bool  # the others say how they would do it before the plan is drawn up
    words: str  # for people


SCALES: dict[Size, Scale] = {
    "quick": Scale("2 stages", 2, 30, 1200, 300, 80, frozenset(), False, "A small tool or page"),
    "normal": Scale("2 to 4 stages", 4, 90, 1800, 420, 150, frozenset({"plan", "hard"}), True, "A program with some features"),
    "full": Scale("4 to 8 stages", 8, 240, 3600, 900, 250, frozenset({"plan", "hard", "attack"}), True, "A large project"),
}  # fmt: skip


def scale(size: Size | None) -> Scale:
    """A feature for an existing project has no size of its own."""
    return SCALES[size or "normal"]
