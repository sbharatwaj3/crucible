"""One question: where should everything go? Asked the first time, and again from the home screen."""

from __future__ import annotations

from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Input, Static

from crucible import settings

from .arena_canvas import Canvas, CanvasView
from .screens import ModeScreen
from .showcase import draw_folder
from .theme import THEMES
from .widgets import KeyLine


class Tree(CanvasView):
    """What the folder will look like."""

    folder = Path()

    def paint(self, c: Canvas) -> None:
        c.clear(THEMES[self.app.mode].bg)
        draw_folder(c, self.app.mode, 0, 0, c.w, c.h, self.folder, self.app.desk.programs(self.folder))


class FolderScreen(ModeScreen):
    BINDINGS = [Binding("escape", "later", show=False)]

    def compose(self) -> ComposeResult:
        desk = self.app.desk
        self.first = not desk.asked()
        with Vertical(id="where"):
            yield Static("Where should Crucible keep everything it makes?", classes="head")
            yield Static("Programs it builds and the results of debates all go into this one folder. Change the path if you want another place.", classes="hint")
            yield Input(str(settings.suggestion() if self.first else desk.builds()), id="path", compact=True)
            yield Static(id="verdict")
            self.sketch = Tree(id="tree")
            yield self.sketch
            yield Static(self._before(), id="before", classes="hint")
        yield KeyLine(id="keys")

    def _before(self) -> str:
        """Nothing is ever moved, so say where the older things are."""
        old = self.app.desk.builds()
        if not old.is_dir() or not any(old.iterdir()):
            return ""
        return f"What it made before stays in {old}. Past debates still opens those results."

    def on_mount(self) -> None:
        super().on_mount()
        self.query_one("#path", Input).focus()
        self._look()

    def keys(self) -> list[tuple[str, str]]:
        return [("Enter", "use this folder"), ("Esc", "decide later" if self.first else "back")]

    def on_input_changed(self) -> None:
        self._look()

    def _look(self) -> None:
        try:
            path = settings.read_path(self.query_one("#path", Input).value)
        except ValueError as error:
            self._say(str(error), wrong=True)
            return
        self._say("This folder is there already. What is in it stays as it is." if path.is_dir() else "This folder will be made for you.")
        self.sketch.folder = path
        self.sketch.redraw()

    def _say(self, words: str, wrong: bool = False) -> None:
        verdict = self.query_one("#verdict", Static)
        verdict.update(words)
        verdict.set_class(wrong, "wrong")

    def on_input_submitted(self) -> None:
        try:
            path = self.app.desk.keep_in(self.query_one("#path", Input).value)
        except ValueError as error:
            self._say(str(error), wrong=True)
            return
        self.app.pop_screen()
        self.app.notify(f"Everything goes into {path}", markup=False)

    def action_later(self) -> None:
        self.app.pop_screen()


__all__ = ["FolderScreen"]
