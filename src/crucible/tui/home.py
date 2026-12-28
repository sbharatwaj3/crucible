"""Where everything starts: the menu, how it works, the models on this machine, and past debates."""

from __future__ import annotations

from collections.abc import Callable

from rich.style import Style
from rich.text import Text
from textual.binding import Binding
from textual.widgets import Static

from crucible.contracts import FAMILIES, AgentId, AgentVisualState, ArenaMode, RunSession
from crucible.engine.store import RunSummary
from crucible.providers.catalog import model_label

from .arena_canvas import BOLD, Canvas, CanvasView, mix
from .factory_canvas import Floor
from .floor import FLOORS
from .floor_sample import LOOP, sample
from .folder import FolderScreen
from .icons import WIDTH, draw_emblem
from .previews import CHARACTER, draw_preview
from .reveal import saved_in
from .screens import Animated, PageScreen, hexes
from .showcase import LEAST, Shown, draw_funnel, draw_picture, draw_steps
from .stages import MODE_NAMES
from .state import ease
from .text import fit, wrap
from .theme import NAMES, THEMES
from .widgets import KeyLine, bar, right
from .wordmark import ROWS, draw_wordmark
from .wordmark import WIDTH as WIDTH_OF_NAME

TAGLINE = "Several AIs argue about your question until one idea is left."
MENU = (
    ("a", "Ask a question", "Write a prompt, choose who debates it, and watch."),
    ("d", "Watch the demo", "A few minutes, step by step. Free, no AI is used."),
    ("b", "Build something", "From a plan you have, or in a project of yours."),
    ("w", "How it works", "The whole thing on six short pages."),
    ("m", "My models", "Which AIs are ready, and how to add one."),
    ("p", "Past debates", "Read or watch one again, or go on with a build."),
    ("f", "My folder", "Where everything it makes is kept."),
)


class HomeView(CanvasView, can_focus=True):
    """The menu, and beside it (or under it, or not at all) a picture of what is chosen."""

    BINDINGS = [
        Binding("up,k", "move(-1)", show=False), Binding("down,j,tab", "move(1)", show=False),
        Binding("enter,space", "open", show=False),
    ]  # fmt: skip
    chosen = 0
    since = 0.0  # when it was chosen
    opened = 0.0  # when the program was started, for the name to be cast once
    _rows: tuple[int, int, int] = (0, 3, 100)  # first row of the menu, rows per entry, its right edge

    def paint(self, c: Canvas) -> None:
        c.clear(THEMES[self.app.mode].bg)
        if c.w >= 156 and c.h >= 35:  # the keys have the last row
            self._wide(c)
        else:
            self._narrow(c)

    def _wide(self, c: Canvas) -> None:
        """A column on the left, and all the rest for the picture."""
        m = 4
        scale = 2 if c.w >= 280 and c.h >= 60 else 1
        wide = max(62, WIDTH_OF_NAME * scale)
        top, foot = 2, c.h - 1
        self._cast_name(c, m, top, scale, 2)
        y = top + ROWS * scale + 1
        for line in wrap(TAGLINE, wide, 2):
            c.text(m, y, line, THEMES[self.app.mode].text, attr=BOLD)
            y += 1
        seats = foot - 5
        self._models(c, m, seats, wide, True)
        room = seats - y - 2
        step = min(6, room // len(MENU))
        self._menu(c, m, y + 1 + (room - step * len(MENU)) // 2, wide, step)
        x = m + wide + 6
        self._picture(c, x, top, c.w - m - x, foot - top)

    def _narrow(self, c: Canvas) -> None:
        """One thing under the other, in the middle of what height there is."""
        m = 4
        step = 2 if c.h >= 29 else 1
        high = 14 + step * len(MENU)
        below = c.h - high - 2 >= LEAST[1] and c.w - 2 * m >= LEAST[0]
        y = 1 if below or c.h < high + 2 else (c.h - high) // 2
        self._cast_name(c, m, y, 1, 1)
        c.text(m, y + ROWS + 1, TAGLINE, THEMES[self.app.mode].text, attr=BOLD)
        self._models(c, m, y + ROWS + 3, c.w - 2 * m, False)
        self._menu(c, m, y + ROWS + 7, min(100, c.w - 2 * m), step)
        if below:
            self._picture(c, m, y + high, c.w - 2 * m, c.h - y - high - 1)

    def _cast_name(self, c: Canvas, x: int, y: int, scale: int, above: int) -> None:
        age = 99.0 if self.app.still else self.app.now - self.opened
        draw_wordmark(c, x, y, self.app.mode, self.app.now, scale, age, above)

    def _models(self, c: Canvas, x: int, y: int, w: int, big: bool) -> None:
        t, ready = THEMES[self.app.mode], self.app.ready
        big = big and w >= 80
        size, each = WIDTH[big], w // 3
        for i, family in enumerate(FAMILIES):
            on, left = family in ready, x + i * each
            draw_emblem(c, left, y, family, AgentVisualState.IDLE if on else AgentVisualState.ERROR, t, self.app.now, big)
            c.text(left + size + 2, y + big, NAMES[family], t.agents[family][0] if on else t.dim, attr=BOLD)
            word = "installed" if on else "not installed" if each - size >= 16 else "missing"
            c.text(left + size + 2, y + 1 + big, word, t.text if on else t.dim)

    def _menu(self, c: Canvas, x: int, y: int, w: int, step: int) -> None:
        """With enough rows, or in a narrow column, the note goes under the title."""
        under = step >= 3 or w < 80 and step == 2
        t = THEMES[self.app.mode]
        self._rows = (y, step, x + w)
        for i, (key, title, note) in enumerate(MENU):
            top, here = y + i * step, i == self.chosen
            if key == "f":
                note = saved_in(str(self.screen.shown.folder), w - 5 if under else w - 23)
            high = 1 if not under else 4 if step > 3 else 2
            if here:
                c.fill(x - 2, top, w + 2, high, t.raised)
                for k in range(high):
                    c.text(x - 2, top + k, "┃", t.accent)
            row = top + (high == 4)
            c.text(x, row, key, t.accent, attr=BOLD)
            c.text(x + 3, row, title, t.accent if here else t.text, attr=BOLD)
            c.text(x + (3 if under else 22), row + under, fit(note, w - (5 if under else 23)), t.text if here else t.dim)

    def _picture(self, c: Canvas, x: int, y: int, w: int, h: int) -> None:
        now = self.app.now
        age = max(0.0, now - self.since) if not self.app.still else 4.0
        draw_picture(c, x, y, w, h, MENU[self.chosen][0], self.screen.shown, now, age)

    def choose(self, number: int) -> None:
        if number != self.chosen:
            self.chosen, self.since = number, self.app.now
        self.redraw()

    def action_move(self, by: int) -> None:
        self.choose((self.chosen + by) % len(MENU))

    def action_open(self) -> None:
        self.screen.open(MENU[self.chosen][0])

    def _at(self, event) -> int | None:
        first, step, end = self._rows
        row = event.y - first
        return row // step if 0 <= row < step * len(MENU) and event.x < end else None

    def on_mouse_move(self, event) -> None:
        if (number := self._at(event)) is not None and number != self.chosen:
            self.choose(number)

    def on_click(self, event) -> None:
        if (number := self._at(event)) is not None:
            self.choose(number)
            self.action_open()


class HomeScreen(Animated):
    BINDINGS = [
        *(Binding(key, f"open('{key}')", show=False) for key, _, _ in MENU),
        Binding("q,escape", "app.quit", show=False),
    ]

    def compose(self):
        self.look()
        self.home = HomeView(id="home")
        yield self.home
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        super().on_mount()
        desk = self.app.desk
        if not desk.settings.seen_home:  # somebody new: point at the demo
            self.home.chosen = [key for key, _, _ in MENU].index("d")
            desk.settings.seen_home = True
            desk.save()
        self.home.since = self.home.opened = self.app.now
        self.home.focus()

    def on_screen_resume(self) -> None:
        super().on_screen_resume()
        self.look()
        self.home.focus()

    def look(self) -> None:
        """Read what the pictures show. Once a visit is enough, and a frame must never wait for a disk."""
        desk = self.app.desk
        models = {f: model_label(desk.settings.models.get(f)) for f in FAMILIES}
        past = [(run.topic, outcome(run), run.started_at[:10]) for run in desk.past()[:20]]
        self.shown = Shown(self.app.mode, self.app.ready, models, past, desk.builds(), desk.programs())

    def restage(self) -> None:
        super().restage()
        self.shown.mode = self.app.mode

    def picture(self) -> CanvasView:
        return self.home

    def moving(self) -> bool:
        return True

    def keys(self) -> list[tuple[str, str]]:
        return [("↑ ↓", "choose"), ("Enter", "open"), ("q", "quit")]

    def action_open(self, key: str) -> None:
        self.open(key)

    def open(self, key: str) -> None:
        self.home.choose([k for k, _, _ in MENU].index(key))
        if key == "a":
            self.app.ask()
        elif key == "b":
            self.app.order()
        elif key == "d":
            self.app.play_demo()
        else:
            self.app.push_screen({"w": GuideScreen, "m": ModelsScreen, "p": PastScreen, "f": FolderScreen}[key]())


# --- how it works -----------------------------------------------------------------------------------

PAGES = (
    ("One question, several AIs, one idea left",
     "Ask one AI for ideas and you mostly get the safe ones, and it likes all of them. Here every model brings two "
     "ideas, and then they attack each other's. Weak ideas die. The strong ones get repaired. At the end you have "
     "one idea that survived, and a full plan for building it."),
    ("Every debate has five steps",
     "A line at the top of the screen always shows which step you are in and says in plain words what is happening."),
    ("How to read an idea",
     "Every idea has a name, one sentence and a health bar. An attack takes health away and leaves two or three words that "
     "say what is wrong. Greek letters are only labels: they stand in for the author, whose name stays secret until the end."),
    ("Four rooms",
     "It is the same debate in a different place, and each room changes the rules a little. Press m at any time to "
     "look at a debate in another room."),
    ("And then it can be built",
     "If the winner is a program, one key has it built: by one model, stage by stage, and it runs after every stage. A rival "
     "attacks the finished whole with real tests, and what breaks is fixed. You see the plan and its limit "
     "first and decide. It also works with something you have already decided on, or inside a project of yours."),
    ("While it runs",
     "A real debate takes 10 to 20 minutes and uses the plans you already have: there is nothing to pay here and no key to "
     "paste. You can leave it alone. When it is done, the winner is explained in plain words, with the full plan behind it. Both "
     "are saved in the folder you chose; press f on the home screen to see or change it."),
)  # fmt: skip
KEYS = (
    ("/", "add a rule or answer a question, such as “it must work offline”"),
    ("space", "freeze the picture to read in peace; the models keep working"),
    ("i", "show your prompt again, and how it was understood"),
    ("?", "explain what is on the screen"),
    ("q", "quit; it asks first, and then every model stops at once"),
)


class GuideView(CanvasView):
    def paint(self, c: Canvas) -> None:
        screen: GuideScreen = self.screen
        t, page = THEMES[self.app.mode], screen.page
        c.clear(t.bg)
        w = min(92, c.w - 6)
        x, y = (c.w - w) // 2, 3 if c.h >= 34 else 1
        for i in range(len(PAGES)):
            c.text(x + i * 5, y, "━━━━", t.accent if i <= page else t.line)
        head, words = PAGES[page]
        c.text(x, y + 2, head, t.accent, attr=BOLD)
        row = y + 4
        for line in wrap(words, w, 6):
            c.text(x, row, line, t.text)
            row += 1
        age = self.app.now - screen.turned
        h, mode = c.h - row - 2, self.app.mode
        if page == 0:
            draw_funnel(c, mode, self.app.now, x, row + 1, w, h, age)
        elif page == 1:
            draw_steps(c, mode, x, row + 1, w, h, age)
        else:
            (self._card, self._rooms, self._foundry, self._keys)[page - 2](c, x, row + 1, w, h, age)

    def _card(self, c: Canvas, x: int, y: int, w: int, h: int, age: float) -> None:
        """A sample idea taking a hit, with what each part means beside it."""
        t = THEMES[self.app.mode]
        wide = min(44, w // 2)
        hit = age % 5 > 1.5
        health = 100 - 40 * ease((age % 5 - 1.5) / 0.8)
        c.fill(x, y, wide, 7, mix(t.raised, t.damage, 0.35 if hit and age % 5 < 2.8 else 0))
        c.text(x + 2, y + 1, "β", t.accent, attr=BOLD)
        c.text(x + 4, y + 1, "Porch Light", t.text, attr=BOLD)
        right(c, x + wide - 2, y + 1, str(round(health)), t.text, attr=BOLD)
        for k, line in enumerate(wrap("A small lamp that glows when a far-away friend is free to talk.", wide - 6, 2)):
            c.text(x + 4, y + 2 + k, line, t.dim)
        bar(c, x + 4, y + 4, wide - 6, health, 100 if hit and age % 5 < 2.4 else health, t.accent, t.damage, t.line)
        if hit:
            c.text(x + 4, y + 5, " WON'T WORK ", 0xFFFFFF, t.stamp, BOLD)
        notes = (
            (1, "its letter and name, and its health"), (2, "the idea in one sentence"), (4, "health left"),
            (5, "what the last attack found wrong"),
        )
        for row, words in notes:
            c.text(x + wide + 2, y + row, "‹ " + fit(words, w - wide - 4), t.text)
        meanings = (("clone found", "it already exists"), ("gimmick", "fun once, useless later"),
                    ("too shallow", "nothing special inside"), ("bloated", "tries to do too much"),
                    ("won't work", "cannot work as described"))  # fmt: skip
        for i, (tag, words) in enumerate(meanings):
            if y + 9 + i < c.h:
                c.text(x, y + 9 + i, tag, t.damage_text, attr=BOLD)
                c.text(x + 14, y + 9 + i, words, t.dim)

    def _rooms(self, c: Canvas, x: int, y: int, w: int, h: int, age: float) -> None:
        t = THEMES[self.app.mode]
        each = (w - 6) // 4
        high = min(9, max(4, h - 7))
        for i, mode in enumerate(ArenaMode):
            left = x + i * (each + 2)
            draw_preview(c, left, y, each, high, mode, self.app.now, 0.0)
            c.text(left, y + high + 1, MODE_NAMES[mode], t.accent, attr=BOLD)
            for k, line in enumerate(wrap(CHARACTER[mode], each, 5)):
                c.text(left, y + high + 2 + k, line, t.text)

    def _foundry(self, c: Canvas, x: int, y: int, w: int, h: int, age: float) -> None:
        """A small build, playing on its own round after round."""
        t = THEMES[self.app.mode]
        size = Canvas(w, max(16, min(h, 24)))
        at = age * 1.4 % (LOOP + 4)
        size.clear(t.bg)
        FLOORS[self.app.mode].draw(size, Floor(sample(at), at, int(at * 1000)))
        for row in range(min(size.h, h)):
            c.paste(size, row, 0, w, x, y + row)

    def _keys(self, c: Canvas, x: int, y: int, w: int, h: int, age: float) -> None:
        t = THEMES[self.app.mode]
        for i, (key, words) in enumerate(KEYS):
            row = y + i * (2 if h >= 11 else 1)
            c.text(x, row, key, t.accent, attr=BOLD)
            c.text(x + 8, row, fit(words, w - 8), t.text)


class GuideScreen(Animated):
    BINDINGS = [
        Binding("right,enter,space,down", "turn(1)", show=False),
        Binding("left,up,backspace", "turn(-1)", show=False),
        Binding("escape,w", "app.pop_screen", show=False),
        Binding("q", "app.quit", show=False),
    ]
    page = 0
    turned = 0.0

    def compose(self):
        self.view = GuideView(id="guide")
        yield self.view
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        self.turned = self.app.now
        super().on_mount()

    def picture(self) -> CanvasView:
        return self.view

    def moving(self) -> bool:
        return True

    def keys(self) -> list[tuple[str, str]]:
        out = [("Enter", "next page" if self.page < len(PAGES) - 1 else "done")]
        return [*out, *([("←", "back")] if self.page else []), ("Esc", "close")]

    def action_turn(self, by: int) -> None:
        if self.page + by >= len(PAGES):
            self.app.pop_screen()
            return
        self.page = max(0, self.page + by)
        self.turned = self.app.now
        self.show_keys()
        self.tick()


# --- the models on this machine ---------------------------------------------------------------------


class ModelsScreen(PageScreen):
    """Install, sign in, and one real test question each."""

    BINDINGS = [Binding("c", "check", show=False), Binding("m", "app.pop_screen", show=False)]

    def __init__(self) -> None:
        super().__init__()
        self.found: dict[AgentId, str] = {}

    def keys(self) -> list[tuple[str, str]]:
        return [("c", "ask each one a tiny test question"), ("Esc", "back")]

    def words(self) -> Text:
        t = self.palette
        ink, dim, bold = Style(color=hexes(t.text)), Style(color=hexes(t.dim)), Style(bold=True)
        out = Text().append("My models\n\n", ink + bold)
        out.append(
            "This uses the command line tools of Claude, Gemini and GPT with the accounts you already have. One is enough "
            "to start: it then debates against copies of itself. No keys are needed.\n\n", dim,
        )  # fmt: skip
        for family in FAMILIES:
            install, login = self.app.desk.how_to_get(family)
            ready = family in self.app.ready
            out.append(f"{NAMES[family]}  ", Style(color=hexes(t.agents[family][0]), bold=True))
            out.append(self.found.get(family) or ("installed" if ready else "not installed"), ink + bold)
            out.append("\n")
            if not ready:
                out.append(f"  1. Install it:  {install}\n  2. Sign in:     {login}\n  3. Come back here.\n", ink)
            else:
                out.append(f"  If it is not signed in yet, run:  {login}\n", dim)
            out.append("\n")
        return out

    def on_mount(self) -> None:
        self.app.look_for_models()
        super().on_mount()

    def action_check(self) -> None:
        for family in self.app.ready:
            if self.found.get(family) != "asking...":
                self.found[family] = "asking..."
                self.run_worker(self._check(family), exit_on_error=False)
        self._show()

    async def _check(self, family: AgentId) -> None:
        health = await self.app.desk.check(family)
        self.found[family] = f"ready, answered in {health.latency_ms / 1000:.0f} s" if health.ok else (
            f"not ready: {health.error}" + (f"\n  Try:  {health.fix}" if health.fix else ""))
        self._show()

    def _show(self) -> None:
        self.query_one("#words", Static).update(self.words())


# --- past debates -----------------------------------------------------------------------------------


def outcome(run: RunSummary) -> str:
    return f"winner: {run.champion}" if run.champion else "built" if run.status == "completed" else "did not finish"


class PastView(CanvasView, can_focus=True):
    BINDINGS = [
        Binding("up,k", "move(-1)", show=False), Binding("down,j", "move(1)", show=False),
        Binding("enter,space", "open", show=False),
    ]  # fmt: skip
    chosen = 0

    def paint(self, c: Canvas) -> None:
        t, runs = THEMES[self.app.mode], self.screen.runs
        c.clear(t.bg)
        m = 3
        c.text(m, 1, "Past debates and builds", t.accent, attr=BOLD)
        if not runs:
            c.text(m, 3, "There are none yet. Go back and press a to ask something. Demos are not kept here.", t.text)
            return
        room = max(1, (c.h - 4) // 2)
        first = max(0, min(self.chosen - room // 2, len(runs) - room))
        for k, run in enumerate(runs[first : first + room]):
            row, here = 3 + k * 2, first + k == self.chosen
            if here:
                c.fill(m - 1, row, c.w - 2 * m + 2, 2, t.raised)
            when = run.started_at[:16].replace("T", " ")
            c.text(m, row, fit(run.topic, c.w - 2 * m - 20), t.accent if here else t.text, attr=BOLD)
            right(c, c.w - m, row, when, t.dim)
            ended = outcome(run)
            if run.run_id in self.screen.open_builds:
                ended += ", and the build can go on" if run.champion else ", but can go on"
            by = f", an idea by {NAMES[run.winner]}" if run.winner else ""
            c.text(m, row + 1, fit(f"{ended}{by}", c.w - 2 * m), t.dim)

    def action_move(self, by: int) -> None:
        self.chosen = max(0, min(len(self.screen.runs) - 1, self.chosen + by))
        self.redraw()
        self.screen.show_keys()

    def action_open(self) -> None:
        if self.screen.runs:
            self.screen.play(self.screen.runs[self.chosen].run_id)


class PastScreen(Animated):
    BINDINGS = [
        Binding("g", "go_on", show=False),
        Binding("r", "read", show=False),
        Binding("c", "copy_prompt", show=False),
        Binding("escape,p", "app.pop_screen", show=False),
        Binding("q", "app.quit", show=False),
    ]

    def compose(self):
        self.runs = self.app.desk.past()
        self.open_builds = self.app.desk.unfinished()
        self.view = PastView(id="past")
        yield self.view
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        super().on_mount()
        self.view.focus()

    def picture(self) -> CanvasView:
        return self.view

    def moving(self) -> bool:
        return False

    def keys(self) -> list[tuple[str, str]]:
        more = [("g", "go on building it")] if self._can_go_on() else []
        read = [("r", "read the result")] if self._has_winner() else []
        copy = [("c", "copy the prompt")] if self.runs else []
        return [*([("↑ ↓", "choose"), ("Enter", "watch it")] if self.runs else []), *read, *copy, *more, ("Esc", "back")]

    def _has_winner(self) -> bool:
        return bool(self.runs) and self.runs[self.view.chosen].champion is not None

    def action_read(self) -> None:
        if self._has_winner():
            self._open(self.app.open_result, self.runs[self.view.chosen].run_id)

    def action_copy_prompt(self) -> None:
        if self.runs:
            self.app.copy_to_clipboard(self.runs[self.view.chosen].topic)
            self.app.notify("The prompt is copied", markup=False)

    def _can_go_on(self) -> bool:
        return bool(self.runs) and self.runs[self.view.chosen].run_id in self.open_builds

    def action_go_on(self) -> None:
        if not self._can_go_on():
            return
        try:
            session = self.app.desk.resume(self.runs[self.view.chosen].run_id)
        except Exception as error:  # its folder may be gone, or no model ready
            self.app.notify(f"That build cannot go on: {error}", severity="error", markup=False)
            return
        self.app.begin(session)

    def play(self, run_id: str) -> None:
        self._open(self.app.begin, run_id)

    def _open(self, how: Callable[[RunSession], None], run_id: str) -> None:
        try:
            session = self.app.desk.replay(run_id)
        except Exception as error:  # an old recording may be unreadable; say so and stay here
            self.app.notify(f"That one cannot be played: {error}", severity="error", markup=False)
            return
        how(session)


__all__ = ["HomeScreen", "GuideScreen", "ModelsScreen", "PastScreen"]
