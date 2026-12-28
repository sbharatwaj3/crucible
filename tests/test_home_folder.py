"""One folder for everything: asked for once, used everywhere. And the home screen, which shows what it offers."""

import asyncio
from pathlib import Path

import pytest
from test_guide import office
from test_tui import keys, seen, settle
from typer.testing import CliRunner

from crucible import runtime, settings
from crucible.cli import app as cli
from crucible.contracts import ArenaMode, PipelineEntryKind
from crucible.engine.store import default_runs_dir
from crucible.providers.mock_content import DEMO_BRIEF
from crucible.tui.ask import AskScreen
from crucible.tui.debate_sample import LOOP, sample
from crucible.tui.folder import FolderScreen
from crucible.tui.home import MENU, HomeScreen
from crucible.tui.screens import ArenaScreen


@pytest.fixture
def newcomer(tmp_path, monkeypatch):
    """Somebody who has never been asked, with a home folder of their own."""
    monkeypatch.delenv("CRUCIBLE_RUNS")
    home = tmp_path / "somebody"
    (home / "Projects").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    return home


# --- the setting ------------------------------------------------------------------------------------


def test_the_suggestion_lies_beside_the_projects_somebody_has(newcomer):
    assert settings.suggestion() == newcomer / "Projects" / "Crucible - projects"
    (newcomer / "Projects").rmdir()
    assert settings.suggestion().name == "Crucible - projects"


def test_until_somebody_chooses_there_is_a_default_and_then_everything_moves(newcomer, tmp_path):
    from crucible.desk import Desk

    assert not settings.asked() and settings.folder() == newcomer / "crucible"
    chosen = tmp_path / "Crucible - projects"
    assert Desk().keep_in(f'"{chosen}"') == chosen.resolve() and chosen.is_dir()
    assert settings.asked() and Desk().builds() == chosen.resolve()
    assert default_runs_dir() == chosen.resolve() / "Debate results"


def test_no_program_can_be_given_the_name_of_the_results_folder(tmp_path):
    assert runtime.free_folder(tmp_path, settings.RESULTS).name != settings.RESULTS


@pytest.mark.parametrize(("words", "why"), [("", "Name a folder"), ("  ", "Name a folder"), ("projects", "whole path"), ("{file}", "That is a file"),
                                            ("{file}/below", "cannot be used"), ("{tmp}/no\0where", "cannot be used")])  # fmt: skip
def test_what_cannot_be_a_folder_is_refused_in_plain_words(newcomer, tmp_path, words, why):
    (tmp_path / "file").write_text("x")
    with pytest.raises(ValueError, match=why):
        settings.usable(words.format(file=tmp_path / "file", tmp=tmp_path))
    assert not settings.asked()


def test_a_tilde_and_a_variable_are_understood(newcomer, monkeypatch, tmp_path):
    monkeypatch.setenv("PLACE", str(tmp_path / "there"))
    assert settings.usable("$PLACE") == (tmp_path / "there").resolve()


def test_the_command_shows_and_changes_it(newcomer, tmp_path):
    def typed(*words):
        return CliRunner().invoke(cli, ["folder", *words])

    assert "crucible" in typed().output
    assert typed(str(tmp_path / "My things")).exit_code == 0
    assert "My things" in "".join(typed().output.splitlines())
    assert typed("nowhere").exit_code == 2


async def test_a_debate_and_a_build_both_land_in_a_folder_with_spaces(newcomer, tmp_path):
    from crucible.desk import Desk

    chosen = Desk().keep_in(str(tmp_path / "Crucible - projects"))

    async def ignore(_event): ...

    session = runtime.build_ship(DEMO_BRIEF, parent=Desk().builds(), auto_ship=True, mock=True, speed=0)
    async with asyncio.timeout(240):
        await session.run(ignore)
    done = session.result
    assert Path(done.output_repo_path) == chosen / "porch-light" and done.all_tests_passed and not done.escalated_nodes
    [run] = (chosen / "Debate results").iterdir()
    assert {"CHAMPION_BLUEPRINT.md", "BUILD_DEBRIEF.md"} <= {p.name for p in run.iterdir()}
    assert Desk().programs() == ["porch-light"]
    assert not (newcomer / "warroom").exists()


async def test_a_demo_leaves_nothing_in_the_folder(newcomer, tmp_path):
    from crucible.desk import Desk

    desk = Desk()
    chosen = desk.keep_in(str(tmp_path / "mine"))
    gate = asyncio.Event()
    gate.set()
    session = desk.demo(ArenaMode.WARROOM, gate)
    session.reveal_pause = 0
    for provider in session.providers.values():
        provider.speed = 0

    async def ignore(_event): ...

    await session.run(ignore)
    assert (Path(session.result.export_dir) / "CHAMPION_BLUEPRINT.md").is_file()
    build = desk.build_champion(session.result.blueprint, ArenaMode.WARROOM, demo=True)
    assert not build.request.reports.is_relative_to(chosen)
    assert list(chosen.iterdir()) == []


def test_a_build_from_the_desk_gets_a_folder_of_its_own(newcomer, tmp_path):
    desk = office()[1]
    chosen = desk.keep_in(str(tmp_path / "mine"))
    (chosen / "bakery").mkdir()
    (chosen / "bakery" / "mine.txt").write_text("x")
    build = desk.build(PipelineEntryKind.BUILD, "# Bakery\nOrders.", picks=[], mode=ArenaMode.WARROOM)
    assert build.request.repo == chosen / "bakery-2"


# --- the question -----------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [(80, 24), (100, 30), (160, 44), (282, 73)])
async def test_somebody_new_is_asked_first_and_only_once(newcomer, size):
    app, desk = office()
    async with app.run_test(size=size) as pilot:
        await settle(pilot, lambda: isinstance(app.screen, FolderScreen) and "will be made for you" in seen(app))
        assert "Crucible - projects" in seen(app) and "Debate results" in seen(app) and "Enter use this folder" in keys(app)
        await pilot.press("enter")
        await settle(pilot, lambda: isinstance(app.screen, HomeScreen))
        assert desk.builds() == (newcomer / "Projects" / "Crucible - projects").resolve() and desk.builds().is_dir()
    app, _ = office()
    async with app.run_test(size=size) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, HomeScreen)


async def test_a_wrong_path_is_explained_and_can_be_corrected(newcomer, tmp_path):
    app, desk = office()
    async with app.run_test(size=(120, 36)) as pilot:
        await settle(pilot, lambda: isinstance(app.screen, FolderScreen))
        app.screen.query_one("#path").value = "somewhere"
        await pilot.press("enter")
        await settle(pilot, lambda: "Write the whole path" in seen(app))
        assert isinstance(app.screen, FolderScreen) and not desk.asked()
        app.screen.query_one("#path").value = str(tmp_path / "elsewhere")
        await pilot.press("enter")
        await settle(pilot, lambda: isinstance(app.screen, HomeScreen))
        assert desk.builds() == (tmp_path / "elsewhere").resolve()


async def test_it_can_wait_and_is_not_asked_twice_in_one_visit(newcomer):
    app, desk = office()
    async with app.run_test(size=(120, 36)) as pilot:
        await settle(pilot, lambda: isinstance(app.screen, FolderScreen))
        await pilot.press("escape")
        await settle(pilot, lambda: isinstance(app.screen, HomeScreen))
        await pilot.press("a")
        await settle(pilot, lambda: isinstance(app.screen, AskScreen))
        assert not desk.asked()


async def test_after_a_demo_the_question_comes_with_the_first_prompt(newcomer):
    app, _ = office(start="demo")
    async with app.run_test(size=(120, 36)) as pilot:
        await settle(pilot, lambda: isinstance(app.screen, ArenaScreen))  # `crucible demo` once died right here
        await app.go_home()
        await pilot.press("a")
        await settle(pilot, lambda: isinstance(app.screen, FolderScreen))
        await pilot.press("enter")
        await settle(pilot, lambda: isinstance(app.screen, AskScreen))


async def test_it_can_be_changed_from_home_and_the_old_things_stay(newcomer, tmp_path):
    app, desk = office()
    old = desk.keep_in(str(tmp_path / "old"))
    (old / "a-program" / ".git").mkdir(parents=True)
    async with app.run_test(size=(160, 44)) as pilot:
        await pilot.press("f")
        await settle(pilot, lambda: isinstance(app.screen, FolderScreen) and "What it made before stays in" in seen(app))
        assert "a-program" in seen(app)
        app.screen.query_one("#path").value = str(tmp_path / "new")
        await pilot.press("enter")
        await settle(pilot, lambda: isinstance(app.screen, HomeScreen))
        app.tick()
        await pilot.pause()
        assert app.screen.shown.folder == (tmp_path / "new").resolve() and (old / "a-program").is_dir()


# --- the home screen --------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [(80, 24), (100, 30), (120, 30), (120, 60), (155, 60), (156, 36), (160, 44), (230, 52), (282, 73)])
async def test_every_entry_can_be_read_and_has_a_picture_where_there_is_room(size):
    app, _ = office()
    async with app.run_test(size=size) as pilot:
        for i, (_, title, _) in enumerate(MENU):
            app.screen.home.choose(i)
            app.tick()
            await pilot.pause()
            text = seen(app)
            assert "could not be drawn" not in text
            assert all(other in text for _, other, _ in MENU) and title in text
            if size[0] >= 100:
                assert all(words in text for key, _, words in MENU if key != "f")
            c = app.screen.home.canvas
            framed = any("┌───" in c.line(y) for y in range(c.h))
            assert framed == (size[0] >= 156 or size[1] == 60), size


async def test_what_is_chosen_decides_the_picture(tmp_path):
    app, _ = office()
    async with app.run_test(size=(200, 56)) as pilot:
        home = app.screen.home
        for key, words in (("m", "Nothing is paid"), ("w", "three survive"), ("p", "Nothing yet"), ("f", "Debate results"), ("a", "An example of a debate")):
            home.choose([k for k, _, _ in MENU].index(key))
            home.since = app.now - 5
            app.tick()
            await pilot.pause()
            assert words in seen(app), key


async def test_a_click_opens_only_what_is_under_it():
    app, _ = office()
    async with app.run_test(size=(160, 44)) as pilot:
        await pilot.pause()
        first, step, end = app.screen.home._rows
        await pilot.click("#home", offset=(end + 20, first + 1))  # the picture is not a button
        assert isinstance(app.screen, HomeScreen)
        await pilot.click("#home", offset=(10, first))
        await settle(pilot, lambda: isinstance(app.screen, AskScreen))


def test_the_sample_debate_follows_the_rules_and_ends():
    for at in range(int(LOOP)):
        state = sample(at)
        assert len(state.hits) <= 5 and all(0 <= c.integrity <= 100 for c in state.concepts.values())
    end = sample(LOOP)
    assert len(end.graveyard()) == 3 and end.busy_until < LOOP
