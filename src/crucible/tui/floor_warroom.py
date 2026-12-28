"""War room, second act: the pour. The winning idea is melted down again and runs through channels in the floor, which are
the plan, into moulds, which are its parts. Before a rival may strike, the metal sets: its hammer rings on the casting, a
real failure cracks it and what is inside runs out, and the builder welds it shut."""

from __future__ import annotations

from functools import lru_cache
from math import exp, sin

from crucible.contracts import STATUS_WORDS, AgentVisualState, ArenaMode, NodeStatus

from .arena_canvas import BOLD, Canvas, mix
from .build_state import FLOW, Part
from .factory_canvas import (
    BEAT,
    CRIMSON,
    FLIGHT,
    Floor,
    ago,
    builder_ink,
    calm,
    caption,
    draw_break,
    draw_crew,
    draw_rules,
    draw_ticker,
    embers,
    light,
    noise,
    route,
    seed,
    sparks,
    status_ink,
    strikes,
    supports,
    title_row,
)
from .icons import WIDTH, draw_emblem
from .melt import HOT, draw_melt
from .state import ease
from .text import cells, fit
from .theme import THEMES
from .widgets import right

T = THEMES[ArenaMode.WARROOM]
S = NodeStatus
STEEL, STEEL_LIGHT = 0x4A5568, 0xC3CDDD
PLATE_LIGHT, PLATE_DARK = 0x364152, 0x1D2531
EMBER = 0xF0602A  # what glows in a crack
TROUGH = 0x1C2330


def draw(c: Canvas, f: Floor) -> None:
    c.clear(T.bg)
    roomy = c.w >= 130 and c.h >= 36
    m = 3 if roomy else 1
    top, foot = 9 if roomy else 5, c.h - (9 if roomy else 6)
    boxes = _places(c, m, top, foot - top, f, roomy)
    light(c, _glow(c, m, top, foot - top, f, boxes, roomy), 0, c.h)
    title_row(c, m, 1 if roomy else 0, f, T)
    draw_crew(c, m, 3 if roomy else 1, f, T, roomy)
    _channels(c, m, top, foot - top, f, boxes, roomy)
    for part in f.s.parts.values():
        _mould(c, *boxes[part.id], part, f)
    for part in f.s.parts.values():
        _attack(c, *boxes[part.id], part, f)
    for part in f.s.parts.values():
        x, y, w, _ = boxes[part.id]
        if part.level(f.now) > 0.05 and (part.joined(f.now) or 0) < 4:
            embers(c, x + w / 2, y * 2 + 2, w * 0.45, f.now, seed(part), HOT, 5)
    pot = 20 if roomy else 9
    embers(c, m + pot / 2, (top + foot) - 8, pot * 0.4, f.now, 3, HOT, 12 if roomy else 5, 22)
    half = (c.w - 2 * m) * 3 // 5
    draw_break(c, m, foot + 1, half - 3, 3 if roomy else 3, f, T)
    draw_ticker(c, m + half, foot + 1, c.w - 2 * m - half, 5 if roomy else 3, f, T)
    draw_rules(c, m, c.h - 2 if roomy else c.h - 1, half - 3, f, T)


def moving(f: Floor) -> bool:
    return not f.s.finished or f.now < f.s.busy_until


# --- where things stand -----------------------------------------------------------------------------


def _gap(f: Floor, roomy: bool) -> int:
    """Many stages in a row need the room for their names."""
    if len(f.s.columns()) > 4:
        return 3 if roomy else 2
    return 9 if roomy else 5


def _places(c: Canvas, m: int, y: int, h: int, f: Floor, roomy: bool) -> dict[str, tuple[int, int, int, int]]:
    columns = f.s.columns()
    pot = 20 if roomy else 9
    n = max(1, len(columns))
    gap = _gap(f, roomy)
    w = min(34, (c.w - 2 * m - pot - gap * n) // n)
    out = {}
    for i, column in enumerate(columns):
        most = (11 if roomy else 7) if len(column) == 1 else (8 if roomy else 5)
        each = min(most, max(3, (h - (len(column) - 1) * roomy) // len(column)))
        space = min(3, (h - each * len(column)) // (len(column) + 1)) if len(column) > 1 else 0
        whole = each * len(column) + space * (len(column) - 1)
        top = y + (h - whole) // 2
        for k, part in enumerate(column):
            out[part.id] = (m + pot + gap + i * (w + gap), top + k * (each + space), w, each)
    return out


def _glow(c: Canvas, m: int, y: int, h: int, f: Floor, boxes: dict, roomy: bool) -> list:
    """What throws light on the floor: the pot, and every casting that is still hot."""
    now, pot = calm(c, f.now), 20 if roomy else 9
    flicker = 0.9 + 0.1 * sin(now * 7) * sin(now * 2.3)
    out = [(m + pot / 2, y + h / 2, pot * 1.5, 0xB5672E, 0.30 * flicker)]
    for part in f.s.parts.values():
        x, top, w, high = boxes[part.id]
        joined, level = part.joined(now), part.level(now)
        heat = level * (1 if joined is None else exp(-joined / 2.5))
        color = builder_ink(part, T)[0]
        if part.broken(now):
            color, heat = CRIMSON, 0.8 + 0.2 * sin(now * 6)
        out.append((x + w / 2, top + high / 2 + 0.5, w * 0.95, color, 0.34 * heat * flicker))
    return out


# --- the metal --------------------------------------------------------------------------------------


@lru_cache(maxsize=256)
def _heat(ground: int, main: int, light: int) -> tuple[int, ...]:
    """From the bottom of a pool to its surface."""
    return mix(ground, main, 0.55), main, mix(main, light, 0.5), light, mix(light, HOT, 0.6), HOT


def _wave(x: float, now: float, key: int) -> float:
    """How far the surface stands above its level, in pixels."""
    return 0.5 * sin(x * 0.45 + now * 2.1 + key) + 0.35 * sin(x * 0.19 - now * 1.3)


def _mould(c: Canvas, x: int, y: int, w: int, h: int, part: Part, f: Floor) -> None:
    now, status = f.now, part.status(f.now)
    chosen = f.chosen == part.id
    c.text(x, y, fit(part.title, w - 2), T.accent if chosen else T.text if status is not S.PENDING else T.dim, attr=BOLD)
    if part.is_duel and status is S.PENDING:
        right(c, x + w, y, "duel", T.accent)
    elif part.files and status is not S.PENDING and cells(part.title) + 9 < w:
        right(c, x + w, y, f"{part.files} files" if part.files != 1 else "1 file", T.dim)
    basin, deep = y + 1, h - 2
    if deep > 0:
        _basin(c, x, basin, w, deep, part, f)
    words = caption(f, part)
    c.text(x, y + h - 1, fit(words if cells(words) <= w else STATUS_WORDS[status], w), status_ink(part, now, T))


def _set(part: Part, now: float) -> tuple[float, float]:
    """(how far the metal has set, how far the casting stands out of the way of the hammer), both 0..1.
    Nobody hits a liquid: before it is attacked, the metal becomes something that can break."""
    status, since = part.status(now), part.since(now)
    if status is S.MERGED:
        return ease(since / 0.8) if not part.blows else 1.0, 0.0 if not part.blows else 1 - ease(since / 0.8)
    if status is S.GAUNTLET:
        return ease(since / 0.8), ease(since / 0.8)
    return (1.0, 1.0) if part.broken(now) else (0.0, 0.0)


def _spot(key: int, strike: int, w: int) -> float:
    return w * (0.26 + 0.48 * noise(key, strike))


def _head(high: int) -> int:
    """Pixels the hammer needs above the casting."""
    return max(5, round(high * 0.36)) if high >= 10 else 0


def _basin(c: Canvas, x: int, y: int, w: int, h: int, part: Part, f: Floor) -> None:
    now, top, high = f.now, y * 2, h * 2
    c.fill(x, y, w, h, TROUGH)
    firm, down = _set(part, now)
    main = builder_ink(part, T)[0]
    if firm < 1:
        _pool(c, x, top, w, high, part, now)
    if firm > 0:
        lid = round(_head(high) * down)
        crack = _crack(part, now)
        _casting(c, x, top, w, high, lid, firm, part, now, crack)
        if part.status(now) is S.MERGED and firm >= 1 and down <= 0:
            _finish(c, x, y, w, h, part, f)
    chosen = f.chosen == part.id
    if part.status(now) is not S.MERGED or chosen:  # a finished casting has left its mould
        edge = T.accent if chosen else mix(T.line, main, 0.35 if part.level(now) > 0.02 else 0)
        for i in range(w):
            c.px(x + i, top + high - 1, mix(edge, T.bg, 0.25))
        for j in range(high):
            c.px(x, top + j, edge)
            c.px(x + w - 1, top + j, edge)


def _pool(c: Canvas, x: int, top: int, w: int, high: int, part: Part, now: float) -> None:
    """Metal that is still being poured."""
    key, level = seed(part), part.level(now)
    if level <= 0.02:
        return
    ramp = _heat(T.bg, *builder_ink(part, T))
    depth = level * (high - 0.6)
    for i in range(w):
        surface = high - depth - _wave(i, now, key)
        for j in range(high):
            under = j - surface
            if under < 0:
                continue
            glow = sin(i * 0.31 + now * 0.9 + key) * sin(j * 0.8 - now * 0.7 + i * 0.1)
            c.px(x + i, top + j, ramp[5 if under < 1 else 4 if under < 1.8 else 2 + (glow > 0.35) - (glow < -0.3)])


def _casting(c: Canvas, x: int, top: int, w: int, high: int, lid: int, firm: float, part: Part, now: float, crack) -> None:
    """The set metal: a dark plate with one light edge. What breaks it goes through to where it is still hot."""
    main, key = builder_ink(part, T)[0], seed(part)
    joined = part.joined(now)
    warm = 0.42 * exp(-part.since(now) / 7) if joined is None else 0.24 * exp(-joined / 1.5)  # it cools while it is tested
    high_light, low = mix(PLATE_LIGHT, main, 0.05), mix(PLATE_DARK, main, 0.05)
    blow = part.under_attack(now)
    hit, landed = None, 99.0
    if blow and blow.at <= now and ago(blow, now) is None:
        hit, landed = _struck(blow, key, w, now)
    seam = _spot(key, 99, w)
    for j in range(lid, high):
        k = (j - lid) / max(1, high - 1 - lid)
        row = mix(mix(high_light, low, k), main, warm)
        ragged = seam + (noise(key, j) - 0.5) * 3.4 + (j - lid) * 0.35 * (1 if key % 2 else -1)
        for i in range(w):
            ink = row
            if j == lid:
                ink = mix(row, STEEL_LIGHT, 0.55)
            elif j == high - 1:
                ink = mix(row, 0x000000, 0.45)
            elif i == 0:
                ink = mix(row, STEEL_LIGHT, 0.28)
            elif i == w - 1:
                ink = mix(row, 0x000000, 0.35)
            if hit is not None and landed < 0.5:  # it rings where it was hit
                away = ((i - hit) ** 2 + ((j - lid) * 1.3) ** 2) ** 0.5
                ink = mix(ink, 0xFFFFFF, 0.55 * exp(-landed * 8) * exp(-away / 3.5))
            if crack:
                heat, wide = crack
                away = abs(i - ragged)
                gap = 1.6 * wide * (1.15 - 0.55 * k)
                if away < gap:
                    ink = mix(EMBER, HOT, 0.25 + 0.6 * heat * (1 - away / max(gap, 0.1)))
                else:
                    ink = mix(ink, EMBER, 0.6 * wide * exp(-(away - gap) / 2.2))
            if firm < 1:
                c.px(x + i, top + j, ink, firm)
            else:
                c.px(x + i, top + j, ink)
    if crack and crack[1] > 0.25:  # what was inside runs out
        blow = part.broken(now)
        spread = min(w * 0.34, 1 + (now - blow.judged) * 3.2) * crack[1]
        foot = seam + (high - lid) * 0.35 * (1 if key % 2 else -1)
        for i in range(max(1, int(foot - spread)), min(w - 1, int(foot + spread) + 1)):
            edge = 1 - abs(i - foot) / max(1.0, spread)
            c.px(x + i, top + high - 2, mix(EMBER, HOT, 0.1 + 0.65 * edge + 0.1 * sin(now * 3 + i)))
            if edge > 0.55:
                c.px(x + i, top + high - 3, mix(EMBER, HOT, 0.4 * edge))
    if joined is not None and 0.8 < joined < 2.4:  # one glint runs over it as it is done
        at = (joined - 0.8) / 1.6 * (w + high)
        for j in range(lid, high):
            for d in range(3):
                if 0 <= at - j - d < w:
                    c.px(x + int(at - j - d), top + j, 0xFFFFFF, 0.5 - d * 0.14)


def _finish(c: Canvas, x: int, y: int, w: int, h: int, part: Part, f: Floor) -> None:
    """Its maker's mark, struck into the plate, and that it passed."""
    if h < 3 or w < 12:
        return
    top, high = y * 2, h * 2
    for i in (2, w - 3):
        for j in (2, high - 4) if high >= 10 else ():
            c.px(x + i, top + j, mix(PLATE_LIGHT, STEEL_LIGHT, 0.4))
    word = "✓ passed" if part.attacked or f.whole_attacked else "✓ tested"
    below = h >= 7
    if part.builder:
        size = WIDTH[False]
        row = y + (h - (5 if below else 3) + 1) // 2
        left = x + (w - size) // 2 if below or w < 22 else x + (w - size - 2 - len(word)) // 2
        draw_emblem(c, left, row, part.builder, AgentVisualState.DONE, T, f.now, big=False)
        if below:
            c.text(x + (w - len(word)) // 2, row + 4, word, STEEL_LIGHT)
        elif w >= 22:
            c.text(left + size + 2, row + 1, word, STEEL_LIGHT)
    elif w > len(word) + 2:
        c.text(x + (w - len(word)) // 2, y + h // 2, word, STEEL_LIGHT)


def _struck(blow, key: int, w: int, now: float) -> tuple[float, float]:
    """(where the last strike landed, seconds since)."""
    strike, age = int((now - blow.at) / BEAT), now - blow.at
    return _spot(key, strike if age % BEAT >= FLIGHT else strike - 1, w), strikes(blow, now)[1]


def _crack(part: Part, now: float) -> tuple[float, float] | None:
    """(how hot it still is in there, how wide it stands open), both 0..1."""
    blow = part.broken(now)
    if blow is None:
        return None
    age = now - blow.judged
    healed = 0.85 * part.repaired(now) if part.status(now) is S.BOUNCED else 0.0  # the builder is already welding it
    return 0.7 + 0.3 * sin(now * 4) * exp(-age * 0.15), ease(age / 0.35) * (1 - healed)


def _attack(c: Canvas, x: int, y: int, w: int, h: int, part: Part, f: Floor) -> None:
    """The rival's hammer over the casting; afterwards the sparks of the break, and of the weld."""
    now, key = f.now, seed(part)
    top, high = (y + 1) * 2, (h - 2) * 2
    lid = _head(high)
    if (blow := part.under_attack(now)) and blow.agent and ago(blow, now) is None and lid:
        firm, _ = _set(part, now)
        if firm < 1 or now < blow.at:
            return
        flight, landed = strikes(blow, now)
        strike = int((now - blow.at) / BEAT)
        here, before = _spot(key, strike, w), _spot(key, strike - 1, w)
        tall, half = 3 if lid >= 6 else 2, 4 if w >= 24 else 2
        if flight:  # over to the next spot while it is up, then down
            at, drop = before + (here - before) * ease(min(1.0, flight / 0.6)), flight**4
        else:
            at, drop = here, max(0.0, 1 - ease(max(0.0, landed - 0.06) / 0.45))
        at = round(x + min(max(at, half + 1), w - half - 2))
        low = top + round(drop * (lid - tall))
        main, light = T.agents[blow.agent]
        for j in range(top, low):
            c.px(at, j, mix(STEEL, T.bg, 0.2))
        for j in range(low, low + tall):
            for i in range(-half, half + 1):
                c.px(at + i, j, light if j == low else mix(main, 0x000000, 0.25) if j == low + tall - 1 or i == half else main)
        spot, landed = _struck(blow, key, w, now)
        sparks(c, x + spot, top + lid, landed, key + strike, HOT, 10, 7)
    elif blow := part.broken(now):
        judged = now - blow.judged
        seam = x + _spot(key, 99, w)
        if judged < 1.1:
            for n in range(3):
                sparks(c, seam + 2 * (n - 1), top + lid + 1, judged - n * 0.08, key + n, HOT if n else CRIMSON, 18, 12)
        elif part.status(now) is S.BOUNCED and 0 < (done := part.repaired(now)) < 1 or part.status(now) is S.BOUNCED and judged % 2.2 < 1.4:
            done = part.repaired(now)
            beat = now % 0.35
            line = top + lid + 1 + done * (high - lid - 3)
            tilt = (line - top - lid) * 0.35 * (1 if key % 2 else -1)
            c.spark(round(seam + tilt), round(line), 0xFFFFFF, 0.6 + 0.4 * sin(now * 40))
            sparks(c, seam + tilt, line, beat, int(now / 0.35), 0x9BD4FF, 5, 5)


# --- the channels -----------------------------------------------------------------------------------


def _channels(c: Canvas, m: int, y: int, h: int, f: Floor, boxes: dict, roomy: bool) -> None:
    """The crucible, and the runs from it. A channel fills when the part it comes from has joined."""
    now = f.now
    pot = 20 if roomy else 9
    high = min(h, 12 if roomy else 7)
    gap = _gap(f, roomy)
    top = y + (h - high) // 2
    started = f.s.work_at if f.s.work_at is not None else now
    left = 1 - 0.55 * (f.s.counts(now)[0] / max(1, len(f.s.parts)))
    burners = [(T.agents[a], 0.9 if f.s.doing(a, now) else 0.12) for a in f.s.agents]
    draw_melt(c, m, top, pot, high, now, T.bg, burners, metal=0.35 * (1 - left), flare=0.4 * exp(-max(0.0, now - started)))
    runs = []
    for part in f.s.parts.values():
        sources = [d for d in part.depends_on if d in boxes]
        if not sources:
            runs.append((m + pot - 2, top + high // 2, part, now - started))
        for d in supports(f, part) if sources else ():
            bx, by, bw, bh = boxes[d]
            joined = f.s.parts[d].joined(now)
            runs.append((bx + bw, by + bh // 2, part, -1.0 if joined is None else joined - 0.8))
    entries: dict[str, int] = {}
    for sx, sy, part, age in sorted(runs, key=lambda r: r[3]):  # flowing metal over empty troughs
        tx, ty, tw, th = boxes[part.id]
        k = entries.get(part.id, 0)
        entries[part.id] = k + 1
        end = (ty + 1) * 2 + max(1, (th - 2)) + (k % 2)
        skips = tx - sx > gap + 2
        lane = (y + h) * 2 - 3 if skips else None
        _run(c, route((sx, sy * 2 + 1), (tx, end), tx - 3 - seed(part) % 3, lane), age, now)


def _run(c: Canvas, path: list[tuple[int, int]], age: float, now: float) -> None:
    front = len(path) * ease(age / FLOW) if age > 0 else 0
    for i, (x, y) in enumerate(path):
        if i < front:
            surge = 0.5 + 0.5 * sin(i * 0.55 - now * 7)
            tip = max(0.0, 1 - (front - i) / 5) if front < len(path) else 0.0
            cool = min(0.72, max(0.0, age - 5) / 9)
            ink = mix(mix(mix(0xD9823B, HOT, surge * 0.8), 0xFFFFFF, tip), 0x6B4A33, cool)
        else:
            ink = 0x242C3B
        c.spark(x, y, ink)
        c.spark(x, y + 1, mix(ink, T.bg, 0.3))
        c.spark(x, y - 1, mix(ink, T.bg, 0.55))
        if i < front and i % 3 == 0 and age < 5:
            for d in (-3, 3):
                c.spark(x, y + d, 0xB5672E, 0.10)



