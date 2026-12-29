"""What somebody chose last time, and the one folder that everything goes into. Losing this file costs a few key presses."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, PositiveInt, ValidationError

from .contracts import AgentId, ArenaMode

log = logging.getLogger(__name__)
NAME = "Crucible - projects"  # the folder we suggest
RESULTS = "Debate results"  # beside the programs; it has a space, so no program is ever given this name


class Settings(BaseModel):
    off: list[AgentId] = []  # families left out of the debate
    models: dict[AgentId, str | None] = {}  # family -> model id
    mode: ArenaMode = ArenaMode.WARROOM
    effort: Literal["standard", "high", "max"] = "high"
    web: bool = True
    fitting: bool = True  # call in the strongest model for the hard jobs of a build, whatever is chosen above
    motion: Literal["auto", "full", "light", "still"] = "auto"  # how much the pictures move; auto: as much as the computer can
    seen_home: bool = False
    folder: str | None = None  # for everything we make; None until somebody has been asked
    lead: AgentId = AgentId.CLAUDE  # family that draws the plans and hands out the work
    budgets: dict[AgentId, PositiveInt] = {}  # family -> new tokens in seven days, for one whose CLI does not say what is left


def _path() -> Path:
    database = os.environ.get("CRUCIBLE_DB")
    return (Path(database).parent if database else Path.home() / ".crucible") / "settings.json"


def load() -> Settings:
    """People edit this file by hand, so one bad entry must not cost them the others."""
    try:
        said = json.loads(_path().read_text(encoding="utf-8"))
        try:
            return Settings.model_validate(said)
        except ValidationError as error:
            wrong = {e["loc"][0] for e in error.errors() if e["loc"]}
            log.warning("%s: these entries are not usable and count as not set: %s", _path(), ", ".join(map(str, wrong)))
            return Settings.model_validate({k: v for k, v in said.items() if k not in wrong})
    except (OSError, ValueError, AttributeError):
        return Settings()


def save(settings: Settings) -> None:
    try:
        _path().parent.mkdir(parents=True, exist_ok=True)
        _path().write_text(settings.model_dump_json(indent=2), encoding="utf-8")
    except OSError as error:  # a choice that is not remembered must not stop a debate
        log.warning("settings were not saved: %s", error)


# --- where everything goes --------------------------------------------------------------------------


def asked() -> bool:
    return bool(os.environ.get("CRUCIBLE_RUNS") or load().folder)


def folder() -> Path:
    """One place, whatever folder the command was typed in: programs directly in it, debates in RESULTS."""
    return Path(os.environ.get("CRUCIBLE_RUNS") or load().folder or _unasked())


def _unasked() -> Path:
    """Where things go before anybody has chosen. The program had another name once, and what is there stays there."""
    old = Path.home() / "warroom"
    return old if old.is_dir() else Path.home() / "crucible"


def suggestion() -> Path:
    """Beside the projects somebody already has, or else in their home folder."""
    home = Path.home()
    places = (home / "Projects", home / "projects", Path(home.anchor) / "Projects", home / "Developer", home / "code")
    return next((place for place in places if place.is_dir()), home) / NAME


def read_path(words: str) -> Path:
    """The folder somebody typed. ValueError says in plain words what is wrong with it."""
    words = words.strip().strip('"').strip()
    if not words:
        raise ValueError("Name a folder first.")
    path = Path(os.path.expandvars(words)).expanduser()
    if not path.is_absolute():
        raise ValueError(f"Write the whole path, for example {suggestion()}")
    if path.is_file():
        raise ValueError("That is a file. Name a folder.")
    return path


def usable(words: str) -> Path:
    """The same, made if it was not there, and tried out."""
    path = read_path(words)
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=path):
            pass
    except (OSError, ValueError) as error:
        raise ValueError(f"That folder cannot be used: {getattr(error, 'strerror', None) or error}.") from None
    return path.resolve()
