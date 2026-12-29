"""A live run: its lifetime, its events, and how agents take their turns. No tournament rules here."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any

from pydantic import BaseModel

from crucible.contracts import (
    AGENT_NAMES,
    ROUND_INDEX,
    ROUND_TITLES,
    AgentId,
    AgentProvider,
    AgentVisualState,
    ArenaEvent,
    ConceptPitch,
    EventCallback,
    EventType,
    IdeationBrief,
    RoundKind,
    RuleCode,
    Spent,
    UserDirective,
)
from crucible.providers.limits import read_refusal
from crucible.share import Rooms, spare, tally, told

from .answers import RuleBreak
from .exports import RunResult
from .staging import HOUSE_RULING, OPENING, RULES, WEB_RULES
from .steering import Reach, Steering, cancel_and_wait
from .store import RunStatus, Store
from .stream import AgentFeed, EventStream

log = logging.getLogger(__name__)
GRACE_SECONDS = 30


class Unplayable(Exception):
    """The run cannot go on. str(e) is shown to the user."""


@dataclass(frozen=True)
class Ask:
    """One agent's turn: `read` returns the usable result or raises RuleBreak, which earns one retry.
    After a second break `salvage` makes the best of the answer; without it the turn yields nothing."""

    prompt: str
    model: type[BaseModel]
    read: Callable[[Any], Any]
    salvage: Callable[[Any], Any] | None = None


class LiveSession:
    replay = None

    def __init__(
        self, brief: IdeationBrief, providers: dict[AgentId, AgentProvider], store: Store, *, mock: bool,
        lead: AgentId = AgentId.CLAUDE, look: Callable[[], Awaitable[Rooms]] | None = None,
    ) -> None:  # fmt: skip
        """`look` tells how much of its limit each family has left."""
        if len(providers) < 2:
            raise ValueError("A debate needs at least two providers.")
        self.brief = brief
        self.mode = brief.mode
        self.providers = providers
        self.agents = [agent for agent in AgentId if agent in providers]
        self.models = {a: label for a in self.agents if (label := getattr(providers[a], "model_label", ""))}
        self.lead = next((a for a in self.agents if a.family == lead.family), self.agents[0])
        self.store = store
        self.mock = mock
        self.spent: list[Spent] = []  # what each model has used so far
        self.stand_ins: list[str] = []  # who did whose work, in words
        self._look, self._rooms = look, {}
        self._used_up: set[AgentId] = set()  # families that ran into their limit
        self._untold: list[ArenaEvent] = []  # use that would unmask the champion's author
        self.result: RunResult | None = None
        self.concepts: list[ConceptPitch] = []  # in slot order; slots are random, so order says nothing
        self._steering = Steering()
        self._stream: EventStream | None = None
        self._run_id = ""
        self._started_at = ""
        self._over = False
        self._kind = RoundKind.DIVERGE
        self._failures: dict[AgentId, str] = {}  # this round's

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def asked_for(self) -> list[str]:
        """What the viewer asked for on the way, in their words."""
        return [directive.text for directive in self._steering.directives]

    async def _play(self) -> None:
        """The rounds, from first to last."""
        raise NotImplementedError

    async def run(self, on_event: EventCallback) -> None:
        """Play the whole tournament. A run that cannot finish ends with a fatal run_error, not an exception."""
        if self._stream:
            raise RuntimeError("This engine has already run; build a new one for another debate.")
        self._started_at = datetime.now().isoformat(timespec="seconds")
        try:
            self._run_id = self.store.create_run(self.brief, mock=self.mock)
        except sqlite3.Error as error:
            self._over = True
            self._steering.close()
            self._stream = EventStream(self.store, "", on_event)
            summary = f"The run history cannot be written ({error}). Close other Crucible windows and try again."
            await self._stream.send_unrecorded("run_error", summary=summary, payload={"fatal": True})
            return
        self._stream = EventStream(self.store, self._run_id, on_event)
        delivery = asyncio.ensure_future(self._stream.deliver())
        try:
            try:
                self._open_run()
                await self._play()
            except asyncio.CancelledError:
                self._end("aborted")
                raise
            except Unplayable as error:
                self._emit("run_error", summary=str(error), payload={"fatal": True})
                self._end("failed")
            except Exception as error:
                log.exception("the engine failed")
                summary = f"The engine broke ({type(error).__name__}: {error}). The debate so far is saved."
                self._emit("run_error", summary=summary, payload={"fatal": True})
                self._end("failed")
            self._stream.close()
            await asyncio.wait({delivery})
        finally:
            await cancel_and_wait(delivery)

    async def inject_directive(self, text: str, hard_steer: bool) -> None:
        text = text.strip()
        if not text:
            return
        now = self._stream.now_ms() if self._stream else 0
        directive, reach = self._steering.add(text, hard_steer, self._kind, now)
        too_late = {"summary": f"Too late to change this run: {text}", "payload": {"fatal": False}}
        if self._over:
            await self._stream.send_unrecorded("run_error", **too_late)
        elif self._stream:
            self._announce_directive(directive, reach)
            if reach is Reach.TOO_LATE:
                self._emit("run_error", **too_late)

    def _open_run(self) -> None:
        opening = {
            "run_id": self._run_id,
            "topic": self.brief.topic,
            "mode": self.mode.value,
            "mock": self.mock,
            "agents": [agent.value for agent in self.agents],
            "brief": self.brief.model_dump(mode="json"),
            "models": {agent.value: label for agent, label in self.models.items()},
        }
        self._stream.emit("run_started", summary=self.brief.topic, payload=opening)
        for directive in self._steering.directives:
            self._announce_directive(directive, Reach.NEXT_ROUND)

    def _end(self, status: RunStatus) -> sqlite3.Error | None:
        """Close the run for steering and in the store. Returns what kept the store from saving it."""
        if self._over:
            return None
        self._over = True
        self._steering.close()
        for _ in range(2):
            try:
                self.store.finish_run(self._run_id, status, self._stream.now_ms(), self.result)
                return None
            except sqlite3.Error as error:
                problem = error
        log.warning("could not save how the run ended: %s", problem)
        return problem

    # ------------------------------------------------------------ playing a round

    async def _round(
        self, kind: RoundKind, asks: Callable[[list[UserDirective]], dict[AgentId, Ask]]
    ) -> dict[AgentId, Any]:
        """Everyone's usable results. Agents that failed are missing."""

        async def work(directives: list[UserDirective], attempt: asyncio.Event) -> dict[AgentId, Any]:
            self._failures.clear()
            asked = asks(directives)
            async with asyncio.TaskGroup() as group:
                turns = {
                    agent: group.create_task(self._turn(agent, kind, ask, attempt)) for agent, ask in asked.items()
                }
            return {agent: turn.result() for agent, turn in turns.items() if turn.result() is not None}

        return await self._steering.play(partial(self._announce_round, kind), work)

    async def _turn(
        self, agent: AgentId, kind: RoundKind, ask: Ask, attempt: asyncio.Event, player: AgentId | None = None
    ) -> Any:
        """One agent's result, or None if it failed. Raises only when it is cancelled. `player` is who does it, if
        that is somebody else: whoever has used up its limit has its work done by another."""
        if not player and agent.family in self._used_up:
            if player := self._stand_in(agent, kind):
                self._hand_over(agent, player, kind)
        player = player or agent
        own = player == agent
        feed = AgentFeed(
            self._stream, agent, kind, attempt, [c.codename for c in self.concepts],
            *([self._note_model] if own else [lambda agent, model: None]), self._count,
        )  # fmt: skip
        state, status = OPENING[kind]
        feed.emit("agent_state", visual_state=state, summary=status)
        limit = self.brief.timeout_seconds_per_turn
        try:
            prompt = ask.prompt
            for retried in (False, True):
                async with asyncio.timeout(limit + GRACE_SECONDS):  # in case a provider misses its own
                    answer = await self.providers[player].invoke_structured(
                        prompt=prompt,
                        response_model=ask.model,
                        web_research=self.brief.web_research,
                        effort=self.brief.effort,
                        timeout_seconds=limit,
                        on_event=feed,
                    )
                try:
                    result = ask.read(answer)
                    break
                except RuleBreak as problem:
                    if retried:
                        result = ask.salvage(answer) if ask.salvage else None
                        summary = f"{AGENT_NAMES[agent]} broke the round's rules twice, {HOUSE_RULING[kind]}."
                        feed.emit("run_error", summary=summary, payload={"fatal": False})
                    prompt = (
                        f"{ask.prompt}\n\nYOUR LAST ANSWER BROKE A RULE OF THIS ROUND: {problem}\n"
                        "Do the whole task again and fix exactly that."
                    )
            feed.emit("agent_state", visual_state=AgentVisualState.DONE)
            self._used_up.discard(player.family)  # it was only busy, or its limit has ended
            return result
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            reason = "its call was cancelled from outside"
        except TimeoutError:
            reason = f"no answer after {limit} seconds"
        except Exception as error:
            if asyncio.current_task().cancelling():  # some clients turn our cancel into an error of their own
                raise asyncio.CancelledError from error
            reason = str(error) or type(error).__name__
        if attempt.is_set():
            return None
        if "no valid JSON" not in reason and read_refusal(reason, time.time())[0]:
            self._used_up.add(player.family)
            if other := self._stand_in(agent, kind):
                self._hand_over(agent, other, kind)
                return await self._turn(agent, kind, ask, attempt, other)
        self._report_failure(feed, agent, kind, reason)
        return None

    def _hand_over(self, agent: AgentId, other: AgentId, kind: RoundKind) -> None:
        words = f"{AGENT_NAMES[other]} does the work of {AGENT_NAMES[agent]} in round {ROUND_INDEX[kind]}"
        self.stand_ins.append(words)
        self._emit("run_error", summary=f"{AGENT_NAMES[agent]} has used up its limit. {words}.", payload={"fatal": False})

    def _stand_in(self, agent: AgentId, kind: RoundKind) -> AgentId | None:
        """Who does the work of somebody whose limit is used up. Ideas have to be defended by somebody. The rest the
        others do anyway, and nobody may judge its own idea in another's name, unless only one model is left: then it
        debates itself, as it may from the start. The blueprint has its own order of writers."""
        left = [a for a in self.agents if a.family not in self._used_up]
        if not left or kind is RoundKind.SYNTHESIS or (kind is not RoundKind.MUTATE_OR_KILL and len({a.family for a in left}) > 1):
            return None
        return max(left, key=lambda a: spare(a, self._rooms))

    def _report_failure(self, feed: AgentFeed, agent: AgentId, kind: RoundKind, reason: str) -> None:
        self._failures[agent] = reason
        if kind == RoundKind.SYNTHESIS:  # naming the writer now would name the champion's author
            return
        if kind in (RoundKind.DIVERGE, RoundKind.MUTATE_OR_KILL):
            reason = reason.splitlines()[0]  # validation errors go on to quote the answer
        if feed.is_telling(reason):
            reason = "its answer could not be used"
        title = ROUND_TITLES[kind].lower()
        feed.emit("agent_state", visual_state=AgentVisualState.ERROR, summary=reason)
        summary = f"{AGENT_NAMES[agent]} sits out this round ({title}): {reason}"
        feed.emit("run_error", summary=summary, payload={"fatal": False})

    # ------------------------------------------------------------ events and small helpers

    def _note_model(self, agent: AgentId, model: str) -> None:
        """A CLI said which version it runs. Told once, and only outside the round that hides its writer."""
        if model and self.models.get(agent) != model and self._kind is not RoundKind.SYNTHESIS:
            self.models[agent] = model
            self._emit("model_reported", agent=agent, summary=f"{AGENT_NAMES[agent]} runs {model}", payload={"model": model})

    def _count(self, event: ArenaEvent) -> None:
        """What a turn has used. Whoever writes the blueprint is usually the champion's author, so that waits."""
        tally(self.spent, event.agent, event.payload)
        if self._kind is RoundKind.SYNTHESIS:
            self._untold.append(event)
        else:
            self._emit("model_usage", agent=event.agent, payload=event.payload)

    async def _see_limits(self) -> None:
        """Beside round 1 and never in its way."""
        if self._look:
            self._rooms = await self._look()
            self._emit("limits_read", **told(self.lead, self._rooms, self.agents))

    def _emit(self, event_type: EventType, **fields: Any) -> None:
        self._stream.emit(event_type, round_kind=self._kind, **fields)

    def _announce_round(self, kind: RoundKind, restart: bool) -> None:
        self._kind = kind
        title = ROUND_TITLES[kind]
        payload = {"index": ROUND_INDEX[kind], "title": title, "restart": restart}
        self._emit("round_started", summary=title, payload=payload)
        for rule, chip in RULES[kind]:
            if self.brief.web_research or rule not in WEB_RULES:
                self._emit("rule_triggered", rule=rule, summary=chip)
        if kind == RoundKind.SYNTHESIS:  # everyone looks the same, or the busy one would be the author
            state, status = OPENING[kind]
            for agent in self.agents:
                self._emit("agent_state", agent=agent, visual_state=state, summary=status)

    def _announce_directive(self, directive: UserDirective, reach: Reach) -> None:
        named = {"id": directive.id, "text": directive.text}
        payload = named | {"hard_steer": directive.hard_steer}
        self._emit("user_directive", summary=directive.text, payload=payload)
        if reach is Reach.TOO_LATE:
            return
        rule, chip = RuleCode.USER_DIRECTIVE, f"Your directive #{directive.id}"
        if directive.hard_steer:
            effect = "restarting the round" if reach is Reach.RESTARTS_ROUND else "applies from the next round"
            self._emit("hard_steer", summary=f"Hard steer: {effect}", payload=named)
            rule, chip = RuleCode.HARD_STEER, f"Hard steer #{directive.id}"
        self._emit("rule_triggered", rule=rule, summary=chip)
