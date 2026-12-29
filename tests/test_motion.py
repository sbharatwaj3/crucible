"""How much the pictures move, and how little of the screen is sent for it."""

import build_script
import pytest
from test_v2_tui import BuildScript

from crucible import settings
from crucible.contracts import AgentId, ArenaMode
from crucible.tui import WarRoomApp, floor_colosseum
from crucible.tui.arena_canvas import Canvas, mix
from crucible.tui.build_state import BuildState
from crucible.tui.factory_canvas import Floor, caption, smooth_line
from crucible.tui.floor import FLOORS
from crucible.tui.pace import FPS, LIGHT, SLOWEST, WINDOW, Pace
from crucible.tui.theme import THEMES


class Computer:
    """A clock and a processor in the test's hands."""

    def __init__(self, load=0.1, late=1.0):
        self.now, self.used, self.load, self.late = 100.0, 0.0, load, late

    def run(self, pace, seconds):
        drawn = beats = 0
        for _ in range(round(seconds * FPS)):
            self.now += self.late / FPS
            self.used += self.load / pace.every * self.late / FPS
            drawn += pace.beat()
            beats += 1
        return drawn / beats


def pace_on(computer, level="auto"):
    return Pace(level, wall=lambda: computer.now, own=lambda: computer.used)


def test_a_computer_with_room_shows_everything():
    computer = Computer(load=0.2)
    pace = pace_on(computer)
    assert computer.run(pace, 20) == 1 and not pace.plain


def test_a_computer_that_has_trouble_gets_fewer_pictures_and_no_sparks():
    computer = Computer(load=0.7)
    pace = pace_on(computer)
    computer.run(pace, 20)
    assert 1 < pace.every <= SLOWEST and 0.7 / pace.every <= 0.30 and pace.plain == (pace.every >= LIGHT)
    busy = Computer(load=0.05, late=2.5)  # our own share is small, something else has the computer
    pace = pace_on(busy)
    busy.run(pace, 20)
    assert pace.every == SLOWEST and pace.plain
    busy.late = 1.0
    busy.run(pace, 60)
    assert pace.every == 1  # and back once there is room


def test_it_does_not_go_up_and_down():
    computer, seen = Computer(load=0.4), []
    pace = pace_on(computer)
    for _ in range(60):
        computer.run(pace, 2)
        seen.append(pace.every)
    assert len(set(seen[3:])) == 1


def test_a_rest_says_nothing_about_the_computer():
    computer = Computer(load=0.2)
    pace = pace_on(computer)
    for _ in range(8):
        computer.run(pace, 1)
        computer.now += 60
    assert pace.every == 1


@pytest.mark.parametrize(("level", "share"), [("full", 1), ("light", 1 / LIGHT)])
def test_a_level_somebody_chose_stays(level, share):
    computer = Computer(load=5, late=3)
    pace = pace_on(computer, level)
    assert computer.run(pace, 20) == pytest.approx(share, abs=0.01)


async def test_a_key_changes_it_and_it_is_remembered():

    app = WarRoomApp(BuildScript([e for e in build_script.script() if e.event_type != "gate_decided"][:40], hold=True))
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.pause(0.2)
        assert app.pace.level == "auto"
        for level in ("full", "light", "still", "auto"):
            await pilot.press("a")
            assert app.pace.level == level == settings.load().motion
            assert app.still == (level == "still")


def pictures(mode, plain=False, size=(160, 44)):
    end = build_script.script()[-1].timestamp_ms / 1000 * 0.6
    state = BuildState()
    for event in build_script.script(mode=mode):
        if event.timestamp_ms / 1000 <= end:
            state.apply(event, event.timestamp_ms / 1000)
    canvas = Canvas(*size)
    canvas.plain = plain
    for i in range(WINDOW):
        FLOORS[mode].draw(canvas, Floor(state, end + i / FPS))
        yield canvas, canvas.flush()


@pytest.mark.parametrize("mode", list(ArenaMode))
def test_only_a_small_part_of_the_screen_is_sent_with_each_picture(mode):
    sent = [sum(b - a for _, a, b in dirty) for _, dirty in pictures(mode)][1:]
    assert sum(sent) / len(sent) / (160 * 44) < 0.15


def test_what_is_sent_makes_the_whole_picture():
    """Somebody who only ever receives the changed stretches sees the same as the canvas."""
    seen = [[None] * 160 for _ in range(44)]
    for canvas, dirty in pictures(ArenaMode.WARROOM):
        for y, a, b in dirty:
            for x in range(a, b):
                i = y * 160 + x
                seen[y][x] = (canvas.ch[i], canvas.fg[i], canvas.bg[i], canvas.at[i])
    for y in range(44):
        row = slice(y * 160, (y + 1) * 160)
        assert seen[y] == list(zip(canvas.ch[row], canvas.fg[row], canvas.bg[row], canvas.at[row], strict=True))


def test_a_wide_character_is_never_sent_in_halves():
    c = Canvas(40, 1)
    c.clear(0)
    c.text(10, 0, "日本", 0xFFFFFF)
    c.flush()
    c.clear(0)
    c.text(10, 0, "日木", 0xFFFFFF)
    (_, a, b), *rest = c.flush()
    assert not rest and a <= 12 and b >= 14


# ---------------------------------------------------------------- the pour


def lamp(at, canvas=None):
    """The part called lamp, which is attacked from 69 to 75, `at` seconds into the script."""
    state = build_script.state_at(at)
    canvas = canvas or Canvas(160, 44)
    FLOORS[ArenaMode.WARROOM].draw(canvas, Floor(state, at))
    return canvas


def test_a_rival_hits_something_solid_with_a_hammer_of_its_own_colour():
    green = THEMES[ArenaMode.WARROOM].agents[AgentId.GPT][0]
    building, struck = lamp(68.5), lamp(71.6)

    def around(c):
        rows = [y for y in range(9, 30) if "The lamp" in c.line(y)]  # its own title, not who works on it
        x = c.line(rows[0]).index("The lamp")
        cells = [y * 160 + k for y in range(rows[0] + 1, rows[0] + 9) for k in range(x + 1, x + 20)]
        return {half[i] for i in cells for half in (c.fg, c.bg)}

    assert green not in around(building) and green in around(struck)
    molten = mix(*THEMES[ArenaMode.WARROOM].agents[AgentId.CLAUDE], 0.5)
    assert molten in around(building) and molten not in around(struck)


def test_a_finished_part_says_so_on_the_part_itself():
    done = "\n".join(lamp(80).line(y) for y in range(44))
    assert "✓ passed" in done and "joined, 9 tests" in done and "✓ tested" in done  # the base has only had its own tests


def test_a_stage_that_is_not_attacked_says_when_it_will_be():
    state = build_script.state_at(80)
    state.staged = True
    part = state.parts["lamp"]
    floor = Floor(state, 80)
    assert caption(floor, part) == "joined, 9 tests"
    part.attacked = False
    assert caption(floor, part) == "tested, attack later"
    later = build_script.state_at(95)
    later.staged, later.parts["lamp"].attacked = True, False
    assert caption(Floor(later, 95), later.parts["lamp"]) == "joined, 9 tests"


@pytest.mark.parametrize("size", [(80, 18), (100, 30), (160, 44), (230, 60)])
def test_every_moment_of_an_attack_can_be_drawn(size):
    canvas = Canvas(*size)
    for at in range(80, 400, 3):
        lamp(at / 4, canvas)


def test_the_arm_of_the_siege_engine_never_jumps_and_lets_go_when_the_shot_flies():
    angles = [floor_colosseum._swing(i * floor_colosseum.BEAT / 1000) for i in range(1000)]
    assert abs(angles[0] - floor_colosseum.LET_GO) < 1 and abs(angles[-1] - angles[0]) < 2  # one shot runs into the next
    assert max(abs(a - b) for a, b in zip(angles, angles[1:], strict=False)) < 2 and abs(min(angles) - floor_colosseum.DOWN) < 0.5


def test_a_line_that_moves_glides_instead_of_hopping():
    def shown(shift):
        c = Canvas(40, 20)
        c.clear(0)
        smooth_line(c, (5 + shift, 4), (31 + shift, 33 - shift), 0xFFFFFF)
        return [half[i] & 255 for i in range(40 * 20) for half in (c.fg if c.ch[i] == "▀" else c.bg, c.bg)]

    steps = [shown(i / 10) for i in range(30)]
    assert max(abs(a - b) for one, two in zip(steps, steps[1:], strict=False) for a, b in zip(one, two, strict=True)) < 90  # of 255
    light = [sum(step) for step in steps]
    assert max(light) / min(light) < 1.12  # and it does not get brighter and darker on its way


@pytest.mark.parametrize("size", [(80, 19), (160, 44), (230, 60)])
def test_the_drawing_instrument_turns_in_small_steps(size):
    """Nothing in the picture of the planning jumps from dark to bright between two pictures."""
    from crucible.tui.launch_gate import GateView

    state, canvas, before, worst = build_script.state_at(1), Canvas(*size), None, 0
    for i in range(20):
        canvas.clear(THEMES[ArenaMode.WARROOM].bg)
        GateView._thinking(None, canvas, Floor(state, 1 + i / FPS), THEMES[ArenaMode.WARROOM])
        rows = range(size[0] * (size[1] - 8))
        now = [(ink >> s) & 255 for k in rows for ink in (canvas.fg[k] if canvas.ch[k] == "▀" else canvas.bg[k], canvas.bg[k]) for s in (16, 8, 0)]
        assert any(v > 120 for v in now)
        if before:
            worst = max(worst, sum(abs(a - b) > 150 for a, b in zip(now, before, strict=True)) / len(now))
        before = now
    assert worst < 0.004
