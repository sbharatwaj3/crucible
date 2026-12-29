"""Everything the interface can ask of the rest of the program: models, settings, new debates, old ones."""

from __future__ import annotations

import asyncio
import contextlib
import tempfile
from collections.abc import Sequence
from pathlib import Path

from . import runtime, settings
from .contracts import (
    AgentId,
    ArenaMode,
    BuildSession,
    ChampionBlueprint,
    IdeationBrief,
    PipelineEntryKind,
    ProviderHealth,
    RunSession,
    Size,
)
from .engine.explain import explain
from .engine.replay import ReplaySession
from .engine.store import RunSummary, Store, export_run
from .foundry.checkpoints import Checkpoints
from .foundry.scheduler import BuildRequest
from .prompts import TemplateCompiler
from .providers.catalog import ModelOption, model_label, models
from .providers.registry import PROVIDERS, Pick, build_providers, fitting, installed, resolve, run_doctor
from .settings import Settings


class Desk:
    def __init__(self, lead: AgentId | None = None) -> None:
        """`lead` counts for as long as this desk does; the settings keep theirs."""
        self.settings: Settings = settings.load()
        self.lead = lead

    def save(self) -> None:
        settings.save(self.settings)

    def installed(self) -> list[AgentId]:
        return installed()

    def models(self, family: AgentId) -> list[ModelOption]:
        """May take a second or two; call it from a thread."""
        return models(family)

    def how_to_get(self, family: AgentId) -> tuple[str, str]:
        """(install, sign in)"""
        return PROVIDERS[family].install, PROVIDERS[family].login

    async def check(self, family: AgentId) -> ProviderHealth:
        """One tiny real question."""
        return (await run_doctor(build_providers_for(family)))[0]

    def prompt(self, brief: IdeationBrief) -> str:
        """The exact text of round 1."""
        return TemplateCompiler().diverge(brief, [])

    def cast(self, picks: Sequence[Pick]) -> list[Pick]:
        """Somebody may be faster than the model lists, so what is missing is filled in here."""
        return fitting(picks) if self.settings.fitting else resolve(picks)

    def start(self, brief: IdeationBrief, picks: Sequence[Pick], build: bool = False, size: Size | None = None) -> RunSession:
        picks = self.cast(picks)
        if build:
            return runtime.build_ship(brief, parent=self.builds(), picks=picks, size=size, lead=self.lead)
        return runtime.build_session(brief, picks=picks, lead=self.lead)

    def demo(self, mode: ArenaMode, gate: asyncio.Event) -> RunSession:
        away = Path(tempfile.mkdtemp(prefix="crucible-demo-"))  # nobody keeps a demo
        return runtime.build_session(runtime.demo_brief(mode), mock=True, gate=gate, runs_dir=away)

    def builds(self) -> Path:
        """Where new programs go when nobody said otherwise: a folder of its own for each, in here."""
        return settings.folder()

    def programs(self, folder: Path | None = None) -> list[str]:
        """The names of what has been built, newest first."""
        try:
            there = [p for p in (folder or self.builds()).iterdir() if p.is_dir() and (p / ".git").exists()]
            return [p.name for p in sorted(there, key=lambda p: p.stat().st_mtime, reverse=True)]
        except OSError:
            return []

    def asked(self) -> bool:
        """Somebody has said where everything should go."""
        return settings.asked()

    def keep_in(self, words: str) -> Path:
        """From now on everything goes into this folder. ValueError says why it cannot."""
        path = settings.usable(words)
        self.settings.folder = str(path)
        self.save()
        return path

    def line_up(self) -> list[Pick]:
        """Who took part last time, without those that are gone. ValueError if nobody is left."""
        chosen = self.settings
        here = [f for f in self.installed() if f not in chosen.off]
        if not here:
            raise ValueError("no model is ready. Open My models to see how to add one.")
        return self.cast([Pick(f, chosen.models.get(f), model_label(chosen.models.get(f))) for f in here])

    def build(
        self, kind: PipelineEntryKind, spec: str, *, folder: str = "", picks: Sequence[Pick], mode: ArenaMode, effort: str = "high",
        size: Size | None = None, debated: bool = False, asked: str = "",
    ) -> BuildSession:  # fmt: skip
        """A program from a plan, or with `folder` something new in the project that lives there. What nobody has
        `debated` yet, the models are asked about once before it is planned."""
        title = runtime.title_of(spec)
        repo = Path(folder) if folder else runtime.free_folder(self.builds(), title)
        request = BuildRequest(entry_kind=kind, title=title, spec=spec, repo=repo, new=not folder, mode=mode, effort=effort,
                               size=size, council=not (folder or debated), asked=asked, lead=self.lead)  # fmt: skip
        return runtime.build_foundry(request, picks=self.cast(picks))

    def build_champion(self, blueprint: ChampionBlueprint, mode: ArenaMode, demo: bool = False, asked: str = "") -> BuildSession:
        """The winner of a debate that is over. After the demo, the second half of the demo."""
        if demo:
            return runtime.demo_build(blueprint, mode)
        return self.build(PipelineEntryKind.BUILD, runtime.blueprint_spec(blueprint), picks=self.line_up(), mode=mode, effort=self.settings.effort,
                          debated=True, asked=asked)  # fmt: skip

    def past(self) -> list[RunSummary]:
        """The user's own. Demos are recorded too, but nobody comes back for them."""
        store = Store()
        try:
            store.tidy()
            return [run for run in store.list_runs() if not run.mock]
        finally:
            store.close()

    def unfinished(self) -> set[str]:
        """Builds that can be gone on with."""
        store = Store()
        try:
            return set(Checkpoints(store).unfinished())
        finally:
            store.close()

    def resume(self, run_id: str) -> BuildSession:
        return runtime.resume_foundry(run_id, picks=self.line_up, lead=self.lead)

    async def explain(self, run_id: str) -> ChampionBlueprint:
        """The winner of an old debate in plain words, kept from then on. RuntimeError if nobody could."""
        store = Store()
        try:
            result = store.load_result(run_id)
            providers = build_providers(picks=self.line_up())
            brief, blueprint = result.brief, result.blueprint
            plain = await explain(providers, TemplateCompiler(), brief, result.directives, blueprint, result.written_by)
            if plain is None:
                raise RuntimeError("no model could do it right now. My models on the home screen can check them")
            store.add_plain(run_id, plain)
            _export_again(store, run_id, result.export_dir)
            return blueprint.model_copy(update={"plain": plain})
        finally:
            store.close()

    def replay(self, run_id: str) -> RunSession:
        return ReplaySession(Store(), run_id)


def _export_again(store: Store, run_id: str, folder: str) -> None:
    if folder and Path(folder).is_dir():  # one that was thrown away stays away
        with contextlib.suppress(OSError):
            export_run(store, run_id)


def build_providers_for(family: AgentId) -> dict:
    return {family: next(iter(build_providers(picks=[Pick(family)]).values()))}
