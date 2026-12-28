"""The program is called Crucible, everywhere a person can read it."""

import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from crucible import settings
from crucible.cli import app
from crucible.contracts import ArenaMode
from crucible.tui.arena_canvas import Canvas, contrast
from crucible.tui.theme import THEMES
from crucible.tui.wordmark import _LEFT, _LETTERS, _POT, CAST, ROWS, WIDTH, draw_wordmark

ROOT = Path(__file__).parents[1]


def drawn(mode=ArenaMode.WARROOM, now=12.0, age=99.0, scale=1):
    c = Canvas(WIDTH * scale + 8, ROWS * scale + 4)
    c.clear(THEMES[mode].bg)
    assert draw_wordmark(c, 4, 3, mode, now, scale, age, 2) == WIDTH * scale
    return c


def pixel(c, x, y):
    i = (y >> 1) * c.w + x
    return c.bg[i] if y & 1 or c.ch[i] != "▀" else c.fg[i]


@pytest.mark.parametrize("mode", list(ArenaMode))
def test_every_letter_can_be_read_in_every_room(mode):
    c = drawn(mode)
    ground = THEMES[mode].bg
    for left, glyph in zip(_LEFT, _LETTERS, strict=True):
        for j, bits in enumerate(glyph):
            for i, bit in enumerate(bits):
                if bit == "#" and glyph is not _POT:
                    assert contrast(pixel(c, 4 + left + i, 6 + j), ground) > 2.4


def test_it_stays_inside_its_place_and_cools_once():
    for scale in (1, 2):
        c = drawn(scale=scale)
        ground = THEMES[ArenaMode.WARROOM].bg
        assert all(pixel(c, x, y) == ground for y in range(c.h * 2) for x in (0, 1, c.w - 1))
        assert all(pixel(c, x, y) == ground for y in range((3 + ROWS * scale) * 2, c.h * 2) for x in range(c.w))
    x, y = 4 + _LEFT[-1], 6 + 4  # the last letter
    hot, cold, later = (pixel(drawn(age=a), x, y) for a in (0.1, CAST, 50))
    assert hot != cold == later


def test_nobody_reads_the_old_name():
    said = CliRunner().invoke(app, ["--help"]).output + CliRunner().invoke(app, ["build", "--help"]).output
    assert "crucible" in said and "warroom" not in said.replace("[default: warroom]", "").replace("<warroom|", "").lower()
    readme = re.sub(r"\S*ai-agent-warroom\S*|images/warroom.png", "", (ROOT / "README.md").read_text(encoding="utf-8"))
    assert "warroom" not in readme and readme.count("War room") == 2  # one of the four rooms is still called that


def test_what_was_made_under_the_old_name_is_still_found(tmp_path, monkeypatch):
    monkeypatch.delenv("CRUCIBLE_RUNS")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert settings.folder() == tmp_path / "crucible"
    (tmp_path / "warroom").mkdir()
    assert settings.folder() == tmp_path / "warroom"
