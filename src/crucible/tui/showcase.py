"""The picture on the home screen: whatever is chosen in the menu, shown instead of described."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from crucible.contracts import FAMILIES, AgentId, AgentVisualState, ArenaMode

from .arena_canvas import BOLD, Canvas, mix
from .debate_sample import LOOP, OPENS, sample
from .factory_canvas import Floor
from .floor import FLOORS
from .floor_sample import LOOP as BUILD_LOOP
from .floor_sample import sample as build_sample
from .icons import WIDTH, draw_emblem, stamp
from .lettering import BIG, SMALL, draw_banner, name_plate
from .stages import MODE_NAMES, STAGES
from .state import ease
from .text import cells, fit
from .theme import NAMES, THEMES, View
from .widgets import right

LEAST = (80, 28)  # cells a picture needs, frame and caption included
STAY = 7.0  # seconds the demo's picture spends in each room
STEP_WORDS = (
    ("Pitch", "Each model invents two ideas alone."),
    ("Attack", "They hunt for flaws in ideas they did not write."),
    ("Kill one, fix one", "Each author gives up one idea and repairs the other."),
    ("Vote", "They rank what is left, but never their own."),
    ("Blueprint", "The winner becomes a plan you can build from."),
)


@dataclass
class Shown:
    """What the pictures need to know, read once and not in every frame."""

    mode: ArenaMode
    ready: Sequence[AgentId] = ()
    models: dict[AgentId, str] = field(default_factory=dict)  # family -> what it runs, in words
    past: Sequence[tuple[str, str, str]] = ()  # (question, how it ended, when), newest first
    folder: Path = Path()
    programs: Sequence[str] = ()  # what has been built in there


def draw_picture(c: Canvas, x: int, y: int, w: int, h: int, key: str, shown: Shown, now: float, age: float) -> None:
    """A framed picture for one entry of the menu, with a line underneath that says what it is."""
    t = THEMES[shown.mode]
    room = list(ArenaMode)[int(age / STAY) % len(ArenaMode)] if key == "d" else shown.mode
    tile = Canvas(w - 2, h - 4)
    tile.clear(THEMES[room].bg)
    PICTURES[key](tile, shown, room, now, age)
    c.text(x, y, "┌" + "─" * (w - 2) + "┐", t.line)
    c.text(x, y + h - 3, "└" + "─" * (w - 2) + "┘", t.line)
    for row in range(tile.h):
        c.text(x, y + 1 + row, "│", t.line)
        c.text(x + w - 1, y + 1 + row, "│", t.line)
        c.paste(tile, row, 0, tile.w, x + 1, y + 1 + row)
    c.text(x, y + h - 1, fit(CAPTIONS[key].format(room=MODE_NAMES[room]), w), t.dim)


CAPTIONS = {
    "a": "An example of a debate, in the room you used last: {room}.",
    "d": "One debate, four rooms to watch it in. This is the {room}.",
    "b": "An example of a build. Each part is attacked by a rival before it may join.",
    "w": "Six ideas go in and one comes out.",
    "m": "They use the accounts you already have. Nothing is paid here.",
    "p": "Your latest ones. Demos are not kept.",
    "f": "Every program gets a folder of its own. Press Enter to choose another place.",
}


def _debate(c: Canvas, shown: Shown, room: ArenaMode, now: float, age: float) -> None:
    at = (age + OPENS) % LOOP
    STAGES[room].draw(c, View(sample(at), at, int(at * 1000)))


def _build(c: Canvas, shown: Shown, room: ArenaMode, now: float, age: float) -> None:
    at = age * 1.4 % (BUILD_LOOP + 4)
    FLOORS[room].draw(c, Floor(build_sample(at), at, int(at * 1000)))


def _how(c: Canvas, shown: Shown, room: ArenaMode, now: float, age: float) -> None:
    w = min(150, c.w - 8)
    x, spare = (c.w - w) // 2, c.h - 16
    tall = spare >= 12
    y = max(1, (c.h - (17 + 3 * len(STEP_WORDS) if tall else 16)) // 2)
    draw_funnel(c, room, now, x, y, w, 16, age)
    if tall:
        draw_steps(c, room, x, y + 18, w, 15 if spare >= 18 else 10, age)


def _models(c: Canvas, shown: Shown, room: ArenaMode, now: float, age: float) -> None:
    t = THEMES[room]
    each = (c.w - 4) // 3
    scale = next((s for s in (6, 4, 2) if 13 * s <= each and 5 * s + 8 <= c.h), 1)
    y = max(1, (c.h - 5 * scale - 5) // 2)
    for i, family in enumerate(FAMILIES):
        on = family in shown.ready
        left = 2 + i * each + (each - WIDTH[True] * scale) // 2
        stamp(c, left, y, family, t, mix(t.bg, t.dim, 0.5), 1.0 if on else 0.0, scale)
        words = ((NAMES[family], t.agents[family][0] if on else t.dim, BOLD), ((shown.models.get(family) or "its usual model") if on else "", t.text, 0),
                 ("installed" if on else "not installed", t.dim, 0))  # fmt: skip
        for k, (line, color, attr) in enumerate(words):
            line = fit(line, each - 2)
            c.text(2 + i * each + (each - cells(line)) // 2, y + 5 * scale + 2 + k, line, color, attr=attr)


def _past(c: Canvas, shown: Shown, room: ArenaMode, now: float, age: float) -> None:
    t, m = THEMES[room], 3
    if not shown.past:
        c.text(m, 2, "Nothing yet. Your first debate will be here.", t.text)
        return
    for i, (question, outcome, when) in enumerate(shown.past[: (c.h - 2) // 4]):
        y = 2 + i * 4
        start = right(c, c.w - m, y, when, t.dim)
        c.text(m, y, fit(question, start - m - 2), t.text, attr=BOLD)
        c.text(m, y + 1, fit(outcome, c.w - 2 * m), t.accent if i == 0 else t.dim)


def _folder(c: Canvas, shown: Shown, room: ArenaMode, now: float, age: float) -> None:
    t, w = THEMES[room], min(110, c.w - 8)
    x, gap = (c.w - w) // 2, 2 if c.h >= 30 else 1
    plate = name_plate(shown.folder.name, w, 11, ((BIG, 2), (BIG, 1), (SMALL, 1)))
    lines = plate[2] if plate else ()
    tall = (plate[0].height * plate[1] + 2) // 2 if plate else 0
    rows = gap * (min(len(shown.programs), 12) + 4)
    y = max(1, (c.h - tall * len(lines) - rows - 2) // 2)
    for i, line in enumerate(lines):
        draw_banner(c, x, (y + i * tall) * 2, line, t.accent, plate[0], plate[1])
    draw_folder(c, room, x, y + tall * len(lines) + 1, w, rows, shown.folder, shown.programs, gap)


PICTURES = {"a": _debate, "d": _debate, "b": _build, "w": _how, "m": _models, "p": _past, "f": _folder}


# --- pieces that other pages show too ---------------------------------------------------------------


def draw_folder(c: Canvas, mode: ArenaMode, x: int, y: int, w: int, h: int, folder: Path, programs: Sequence[str], gap: int = 1) -> None:
    """The folder and what goes into it: the programs that are there, or two made-up ones."""
    t = THEMES[mode]
    c.text(x, y, fit(str(folder), w), t.accent, attr=BOLD)
    names = list(programs[: max(1, h // gap - 3)]) or ["porch-light", "same-supper"]
    notes = ["a program it built"] if programs else ["a program it built (an example)", "each one gets a folder of its own"]
    rest = len(programs) - len(names)
    rows = [(name, notes[i] if i < len(notes) else "") for i, name in enumerate(names)]
    rows += [(f"and {rest} more", "")] if rest > 0 else []
    rows.append(("Debate results", "the winning ideas, each with its full plan"))
    wide = min(max(cells(name) for name, _ in rows), max(14, w // 2)) + 3
    for i, (name, note) in enumerate(rows):
        row = y + (1 + i) * gap
        for k in range(1, gap):
            c.text(x, row - k, "│", t.line)
        c.text(x, row, "└─" if i == len(rows) - 1 else "├─", t.line)
        c.text(x + 3, row, fit(name, wide - 2), t.text)
        c.text(x + 3 + wide, row, fit(note, w - wide - 3), t.dim)


def draw_funnel(c: Canvas, mode: ArenaMode, now: float, x: int, y: int, w: int, h: int, age: float) -> None:
    """Three models, six ideas, three left, one."""
    t = THEMES[mode]
    big = h >= 16
    size, each = WIDTH[big], w // 3
    for i, family in enumerate(FAMILIES):
        draw_emblem(c, x + i * each + (each - size) // 2, y, family, AgentVisualState.THINKING, t, now, big)
    row = y + (6 if big else 4)
    for stage, (alive, note) in enumerate((((0, 1, 2, 3, 4, 5), "six ideas"), ((1, 2, 4), "three survive"), ((2,), "one wins"))):
        shown = ease((age - 0.5 - stage * 1.1) / 0.5)
        if shown <= 0 or row >= c.h - 1:
            break
        wide = w // 6 - 2
        for i in range(6):
            color = t.accent if i in alive else t.line
            for px in range(wide):
                for py in range(2 if i in alive else 1):
                    c.px(x + i * (wide + 2) + px, row * 2 + py, mix(t.bg, color, shown))
        c.text(x, row + 1, note, mix(t.bg, t.dim, shown))
        row += 3


def draw_steps(c: Canvas, mode: ArenaMode, x: int, y: int, w: int, h: int, age: float) -> None:
    t = THEMES[mode]
    gap = 3 if h >= 15 else 2
    lit = int(age / 1.2) % (len(STEP_WORDS) + 1)
    for i, (name, words) in enumerate(STEP_WORDS):
        here = i == lit
        c.text(x, y + i * gap, str(i + 1), t.accent, attr=BOLD)
        c.text(x + 4, y + i * gap, name, t.accent if here else t.text, attr=BOLD)
        c.text(x + 24, y + i * gap, fit(words, w - 24), t.text if here else t.dim)


__all__ = ["LEAST", "Shown", "draw_folder", "draw_funnel", "draw_picture", "draw_steps"]
