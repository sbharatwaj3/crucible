"""A tiny scripted debate for the home screen: the demo's own ideas, played in a loop in the real rooms."""

from __future__ import annotations

from functools import lru_cache

from crucible.contracts import ROUND_INDEX, ROUND_TITLES, AgentId, AgentVisualState, ArenaEvent, RoundKind
from crucible.contracts.rules import BASE_DAMAGE, MUTATION_HEAL
from crucible.providers.mock_content import ATTACKS, CONCEPTS, DEMO_BRIEF, SEARCHES, WEAK

from .state import ArenaState

C, G, P = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
V = AgentVisualState
LOOP = 56.0  # seconds one debate takes
OPENS = 6.5  # where it is when somebody arrives: the ideas are just coming in
SEATS = dict(zip("αβγδεζ", CONCEPTS, strict=True))
HITS = ((G, "Porch Light"), (C, "Window Seat"), (P, "Question Jar"), (C, "Orbit"), (P, "Porch Light"))
WINNER = "Porch Light"


@lru_cache(maxsize=1)
def _events() -> list[ArenaEvent]:
    out: list[ArenaEvent] = []
    slot_of = {name: slot for slot, name in SEATS.items()}
    health = dict.fromkeys(CONCEPTS, 100)

    def add(at: float, event: str, agent: AgentId | None = None, slot: str | None = None, **more) -> None:
        out.append(ArenaEvent(timestamp_ms=int(at * 1000), event_type=event, agent=agent, target_slot=slot, **more))

    def begin(at: float, kind: RoundKind, state: V) -> None:
        payload = {"index": ROUND_INDEX[kind], "title": ROUND_TITLES[kind], "restart": False}
        add(at, "round_started", round_kind=kind, payload=payload)
        for agent in (C, G, P):
            add(at, "agent_state", agent, visual_state=state)

    def shown(name: str) -> dict:
        return {"codename": name, "one_liner": CONCEPTS[name]["one_liner"], "integrity": health[name]}

    add(0, "run_started", payload={"topic": DEMO_BRIEF.topic, "mock": False, "mode": "warroom", "models": {}, "brief": {},
                                   "agents": [a.value for a in (C, G, P)]})  # fmt: skip
    begin(0, RoundKind.DIVERGE, V.THINKING)
    for agent in (C, G, P):
        for i, (kind, words) in enumerate(SEARCHES[agent]["DivergeResponse"][:4]):
            add(0.4 + i * 1.3 + 0.3 * agent.seat, "web_search", agent, url_or_query=words, payload={"kind": kind})
    for i, (slot, name) in enumerate(SEATS.items()):
        add(6 + i * 0.1, "pitch_submitted", slot=slot, payload=shown(name) | {"demo_moment": ""})
    begin(10, RoundKind.RED_TEAM, V.THINKING)
    for i, (agent, name) in enumerate(HITS):
        severity, tag, argument, fix, urls = ATTACKS[agent, name][:5]
        before, health[name] = health[name], health[name] - BASE_DAMAGE[severity]
        add(11 + i * 5, "attack_beam", agent, slot_of[name], payload={
            "attack_id": f"A{i + 1}", "severity": severity, "verdict_tag": tag, "killing_argument": argument, "demanded_fix": fix,
            "evidence_urls": urls, "integrity_before": before, "integrity_after": health[name]})  # fmt: skip
    begin(36.5, RoundKind.MUTATE_OR_KILL, V.DEFENDING)
    for i, name in enumerate(WEAK):
        add(37 + i * 2.5, "concept_killed", slot=slot_of[name], payload=shown(name) | {"reason": CONCEPTS[name]["kill_reason"]})
    health[WINNER] += MUTATION_HEAL
    better = {"one_liner": CONCEPTS[WINNER]["mutated_one_liner"], "mutation_log": [f"A5: {CONCEPTS[WINNER]['mutations'][P]}"]}
    add(45, "concept_mutated", slot=slot_of[WINNER], payload=shown(WINNER) | better)
    return sorted(out, key=lambda e: e.timestamp_ms)


@lru_cache(maxsize=4)
def _after(count: int) -> ArenaState:
    state = ArenaState()
    for event in _events()[:count]:
        state.apply(event)
    return state


def sample(at: float) -> ArenaState:
    """The little debate as it stands `at` seconds into its round. Drawing never changes it, so frames share it."""
    return _after(sum(e.timestamp_ms <= at * 1000 for e in _events()))
