"""How much the pictures may move. A beautiful room is no good on a computer that is busy with something else."""

from __future__ import annotations

import time
from collections.abc import Callable

FPS = 15  # beats of the clock; a level draws every one of them, or only some
WINDOW = 30  # beats between two looks at the computer
BUSY, IDLE = 0.30, 0.12  # share of one core
LATE = 1.4  # the beats come this much slower than they should: something else needs the computer
SLOWEST = 4  # draws every fourth beat, about 4 pictures a second
LIGHT = 3  # what "light" draws; from here on the extras are left out as well

LEVELS = {
    "auto": "as much as this computer can",
    "full": "everything moves",
    "light": "few pictures, no sparks",
    "still": "nothing moves",
}


class Pace:
    def __init__(self, level: str = "auto", wall: Callable[[], float] = time.perf_counter, own: Callable[[], float] = time.process_time) -> None:
        self._wall, self._own = wall, own
        self.set(level)

    def set(self, level: str) -> None:
        self.level = level
        self.every = LIGHT if level == "light" else 1
        self._beats, self._quiet = 0, 0
        self._last: tuple[float, float] | None = None
        self._before = 0.0

    @property
    def plain(self) -> bool:
        return self.every >= LIGHT

    def beat(self) -> bool:
        """Once for every beat of the clock. True if a picture is due."""
        self._beats += 1
        if self.level == "auto":
            self._look()
        return self._beats % self.every == 0

    def _look(self) -> None:
        now = self._wall()
        rested, self._before = now - self._before > 1, now  # nothing moved for a while, which says nothing
        if rested or not self._last:
            self._last, self._beats = (now, self._own()), 0
            return
        if self._beats % WINDOW:
            return
        wall, own = now - self._last[0], self._own() - self._last[1]
        self._last = now, own + self._last[1]
        share, late = own / max(wall, 0.001), wall * FPS / WINDOW
        if share > BUSY or late > LATE:
            self.every, self._quiet = min(SLOWEST, self.every + 1), 0
        elif share < IDLE and late < 1.2 and self.every > 1:
            self._quiet += 1
            if self._quiet >= 5:  # not at once, or it would go up and down all the time
                self.every, self._quiet = self.every - 1, 0
        else:
            self._quiet = 0
