"""Does it start? Runs the program the way a person would, and looks at its page if it has one.

Passing tests say nothing about a blank screen, and nobody but us sees the screen while a build goes on.
"""

from __future__ import annotations

import asyncio
import os
import re
import shlex
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from crucible.contracts import RepoProfile, WorkshopError
from crucible.providers.base import SpawnError, StreamTimeout, run_streaming

from .checks import _resolve, clean_env

START_SECONDS = 60  # a first start may have to build something
SERVING_SECONDS = 10  # how long something without a page has to stay up
PAGE_SECONDS = 45
BROWSER_WORDS = 400_000  # characters; a busy computer makes a browser complain a lot, and the error we look for comes early
PICTURE = ".warroom/screen.png"  # in the checkout, where the builder can look at it; git ignores the folder
PROGRAMS = ("node", "npm", "uv", "python", "python3")  # what a plan may name; never a shell
_PAGE = re.compile(r"https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?[^\s\"'<>)\]]*")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_SCRIPT_ERROR = re.compile(r'CONSOLE[^\]]*\] "(Uncaught .*?)", source:', re.S)


@dataclass
class Look:
    problem: str = ""  # one line for people; empty if it starts
    output: str = ""
    url: str = ""
    picture: Path | None = None
    lines: list[str] = field(default_factory=list)


def browser() -> str | None:
    """Any Chromium will do. Windows always has one."""
    roots = [os.environ.get(name) for name in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    places = [Path(r, *p) for r in roots if r for p in (("Microsoft", "Edge", "Application", "msedge.exe"), ("Google", "Chrome", "Application", "chrome.exe"))]
    places += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"), Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    named = (shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"))
    return next((str(p) for p in places if p.is_file()), None) or next(filter(None, named), None)


def split(command: str, profile: RepoProfile) -> list[str]:
    """The words of a start command. ValueError if it is not one we would run."""
    words = shlex.split(command)
    if not words or words[0] not in (*PROGRAMS, profile.test_command[0]):
        raise ValueError(f"it has to begin with one of {', '.join(PROGRAMS)}")
    if any(re.search(r"[|&;<>`]|\$\(", word) for word in words):
        raise ValueError("it has to be one plain command")
    return words


async def look(path: Path, profile: RepoProfile, command: str, picture: Path | None = None) -> Look:
    """Start it, wait until it is up or done, look at its page, and stop it again."""
    seen = Look()
    try:
        words = _resolve(split(command, profile), path)
    except (ValueError, WorkshopError) as error:
        seen.problem = f"`{command}` cannot be run: {error}"
        return seen
    up = asyncio.Event()

    async def on_line(line: str) -> None:
        line = _ANSI.sub("", line)
        seen.lines.append(line)
        if not seen.url and (found := _PAGE.search(line)):
            seen.url = found[0].rstrip(".,")
            up.set()

    env = clean_env() | {"BROWSER": "none", "CI": "1"}
    running = asyncio.ensure_future(run_streaming(words, stdin="", env=env, cwd=path, timeout=START_SECONDS + PAGE_SECONDS, on_line=on_line))
    waiting = asyncio.ensure_future(up.wait())
    stderr = ""
    try:
        await asyncio.wait({running, waiting}, timeout=START_SECONDS, return_when=asyncio.FIRST_COMPLETED)
        if seen.url and not running.done():
            await _visit(seen, picture)
        elif not running.done():
            await asyncio.wait({running}, timeout=SERVING_SECONDS)
        if running.done():
            done = running.result()
            stderr = done.stderr_tail
            if done.returncode:
                errors = re.findall(r"^\s*(\w*(?:Error|Exception)\b.*)$", f"{stderr}\n" + "\n".join(seen.lines), re.M)
                said = [line for line in (stderr.splitlines() or seen.lines) if line.strip()] or [f"exit code {done.returncode}"]
                seen.problem = f"It does not start: {(errors[0] if errors else said[-1]).strip()[:300]}"
    except (SpawnError, StreamTimeout) as error:
        seen.problem = f"It does not start: {error}"
    finally:
        for task in (waiting, running):
            task.cancel()
        await asyncio.gather(waiting, running, return_exceptions=True)
    seen.output = ("\n".join(seen.lines[-60:]) + f"\n{stderr}").strip()[-4000:]
    return seen


async def _visit(seen: Look, picture: Path | None) -> None:
    """Open the page unseen, take a picture, and note the errors of its scripts. Without a browser nobody can say."""
    program = browser()
    if not program:
        return
    with tempfile.TemporaryDirectory(prefix="crucible-", ignore_cleanup_errors=True) as tmp:
        shot = Path(tmp) / "screen.png"
        command = [
            program, "--headless=new", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--mute-audio",
            "--enable-logging=stderr", "--enable-unsafe-swiftshader", "--hide-scrollbars", "--window-size=1280,800",
            "--virtual-time-budget=6000", "--disable-sync", "--disable-background-networking", f"--user-data-dir={Path(tmp) / 'profile'}", f"--screenshot={shot}", seen.url,
        ]  # fmt: skip

        async def ignore(_line: str) -> None:
            pass

        said = ""
        try:
            said = (await run_streaming(command, stdin="", env=clean_env(), cwd=Path(tmp), timeout=PAGE_SECONDS, on_line=ignore, keep=BROWSER_WORDS)).stderr_tail
        except StreamTimeout as late:
            said = late.stderr_tail
        except SpawnError:
            pass
        if errors := _SCRIPT_ERROR.findall(said):
            seen.problem = f"The page has a script error: {' '.join(errors[0].split())[:300]}"
        elif "ERR_CONNECTION_REFUSED" in said:
            seen.problem = f"Nothing answers at {seen.url}"
        if picture and shot.is_file():
            picture.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(shot, picture)
            seen.picture = picture
