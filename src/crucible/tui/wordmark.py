"""The name, and what it stands for: the U is the crucible. Three streams run into it, one for each model, and one
runs out of it. The other letters are cast, and lit by its heat."""

from __future__ import annotations

from math import exp, sin

from crucible.contracts import ArenaMode

from .arena_canvas import Canvas, mix
from .factory_canvas import calm, embers
from .melt import HOT, draw_melt
from .state import ease
from .theme import THEMES, C, G, P

HIGH = 12  # pixels: ten for the letters, a gap, and what runs out below them
ROWS = HIGH // 2
GOLD = 0xF2A23C
_C = (".#####", "######", "##....", "##....", "##....", "##....", "##....", "##....", "######", ".#####")
_R = ("#####.", "######", "##..##", "##..##", "######", "#####.", "##.##.", "##.##.", "##..##", "##..##")
_I = ("##",) * 10
_B = ("#####.", "######", "##..##", "##..##", "#####.", "#####.", "##..##", "##..##", "######", "#####.")
_L = ("##...",) * 8 + ("#####",) * 2
_E = ("#####", "#####", "##...", "##...", "####.", "####.", "##...", "##...", "#####", "#####")
_POT = (  # o is where the metal stands
    "##........##", "###oooooo###", ".##oooooo##.", ".##oooooo##.", ".##oooooo##.",
    ".##oooooo##.", ".##oooooo##.", ".###oooo###.", "..########..", "...######...",
)  # fmt: skip
_LETTERS = (_C, _R, _POT, _C, _I, _B, _L, _E)
_LEFT = [sum(len(g[0]) + 1 for g in _LETTERS[:i]) for i in range(len(_LETTERS))]
WORD = _LEFT[-1] + len(_E[0])
_INGOT = 5
WIDTH = WORD + 2 + _INGOT
_U = _LEFT[2] + 6  # the middle of the pot
CAST = 2.8  # seconds until the last letter has cooled


def draw_wordmark(c: Canvas, x: int, y: int, mode: ArenaMode, now: float, scale: int = 1, age: float = 99.0, above: int = 0) -> int:
    """At cell (x, y). `age` is how long ago it was cast, `above` how many free rows the streams may use.
    Returns its width; it is ROWS * scale high."""
    t, top = THEMES[mode], y * 2
    flicker = 0.88 + 0.12 * sin(calm(c, now) * 5) * sin(calm(c, now) * 1.7)

    def dot(px: int, py: int, ink: int, alpha: float = 1.0) -> None:
        for k in range(scale * scale):
            c.px(x + px * scale + k % scale, top + py * scale + k // scale, ink, alpha)

    for left, glyph in zip(_LEFT, _LETTERS, strict=True):
        hot = 1 - ease((age - 0.5 - 0.022 * abs(left + len(glyph[0]) / 2 - _U)) / 1.4)
        for j, bits in enumerate(glyph):
            for i, bit in enumerate(bits):
                if bit != "#":
                    continue
                ink = mix(t.text, t.bg, 0.10 + 0.42 * j / 9)
                if j == 0 or glyph[j - 1][i] != "#":
                    ink = mix(ink, t.text, 0.7)  # the light comes from above
                if glyph is _POT:
                    ink = mix(ink, t.bg, 0.34)
                away = ((left + i - _U) ** 2 + (j - 4) ** 2) ** 0.5
                warm = 0.55 * flicker * exp(-max(0.0, away - 4) / 2.6)
                dot(left + i, j, mix(mix(ink, GOLD, warm), mix(GOLD, HOT, 0.35 + 0.5 * (1 - j / 9)), hot))
    _metal(dot, mode, now)
    _streams(c, x, top, scale, mode, now, above)
    _runner(dot, now, age)
    embers(c, x + _U * scale, top, 3.0 * scale, now, 11, HOT, 4, 5 + 2 * above)
    return WIDTH * scale


def _metal(dot, mode: ArenaMode, now: float) -> None:
    """The three colours in the pot, cut out of a larger melt so that all of them can be seen."""
    t = THEMES[mode]
    pool = Canvas(26, 11)
    pool.clear(t.bg)
    draw_melt(pool, 0, 0, 26, 11, now, t.bg, [(t.agents[a], 1.2) for a in (C, G, P)])
    for j, bits in enumerate(_POT):
        for i, bit in enumerate(bits):
            if bit != "o":
                continue
            px, py = 5 + (i - 3) * 3, 3 + j * 2
            k = (py >> 1) * pool.w + px
            ink = pool.bg[k] if py & 1 else pool.fg[k]
            if j == 1:
                ink = mix(ink, HOT, 0.55 + 0.25 * sin(now * 2.4 + i * 1.3))
            dot(_LEFT[2] + i, j, ink)


def _streams(c: Canvas, x: int, top: int, scale: int, mode: ArenaMode, now: float, above: int) -> None:
    for n, agent in enumerate((C, G, P)):
        main, light = THEMES[mode].agents[agent]
        for j in range(-above * 2, scale):
            falls = 0.5 + 0.5 * sin(j * 0.9 - now * 9 + n * 2.1)
            fade = min(1.0, (j + above * 2 + 1) / 3)
            for k in range(scale):
                c.spark(x + (_LEFT[2] + 4 + 2 * n) * scale + k, top + j, mix(main, light, falls), fade * (0.55 + 0.45 * falls))


def _runner(dot, now: float, age: float) -> None:
    """One stream out, along below the word, into one ingot."""
    end = WORD + 1
    front = _U + (end - _U) * ease((age - 0.2) / 1.6)
    for i in range(_U, end + 1):
        if i > front:
            break
        surge = 0.5 + 0.5 * sin(i * 0.5 - now * 5)
        ink = mix(GOLD, HOT, 0.75 * surge)
        if i <= _U + 1:
            dot(i, 10, ink)  # the tap of the pot
        dot(i, 11, ink)
    full = ease((age - 1.8) / 0.9)  # the stream has to get there first
    for j in range(4):
        for i in range(_INGOT):
            if 3 - j < 4 * full and not (j == 0 and i in (0, _INGOT - 1)):
                ink = mix(HOT, 0xFFFFFF, 0.35) if j == 0 else mix(HOT, GOLD, 0.35 * j + 0.1 * sin(now * 2 + i))
                dot(end + 1 + i, 8 + j, ink)
