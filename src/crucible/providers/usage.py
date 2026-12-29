"""How much of its limit each model has left. All three CLIs say so without calling a model; where one does not
answer, what Crucible itself has used in the last seven days is set against a budget from the settings."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import tempfile
import time
from collections.abc import Collection, Mapping
from datetime import datetime, timedelta
from pathlib import Path

from crucible.contracts import AgentId
from crucible.engine.store import Store
from crucible.share import Room

from .base import child_env, resolve_command, run_streaming

log = logging.getLogger(__name__)
PATIENCE = 10.0  # seconds for one CLI to answer


async def rooms(families: Collection[AgentId], budgets: Mapping[AgentId, int]) -> dict[AgentId, Room]:
    """Never raises: whoever cannot be asked and has no budget is left out."""

    async def one(family: AgentId) -> Room | None:
        try:
            async with asyncio.timeout(PATIENCE):
                left = await _ASK[family]()
        except Exception as error:  # an older CLI, no internet, not signed in, or words we do not know
            log.info("%s does not say what is left: %s", family, error)
            left = None
        if left is not None:
            return Room(min(1.0, max(0.0, left)))
        if budget := budgets.get(family):
            return Room(max(0.0, 1 - await asyncio.to_thread(counted, family) / budget), counted=True)
        return None

    found = await asyncio.gather(*(one(f) for f in families))
    return {family: room for family, room in zip(families, found, strict=True) if room}


def counted(family: AgentId) -> int:
    """Tokens this family has read for the first time or written for Crucible in the last seven days."""
    store = Store()
    try:
        return store.tokens_since(datetime.now() - timedelta(days=7)).get(family, 0)
    finally:
        store.close()


# --- what each of them answers ----------------------------------------------------------------------


async def _run(name: str, *args: str, stdin: str = "", until: str = "") -> str:
    """What a CLI prints, up to a line with `until` in it: one that serves does not end by itself."""
    command = resolve_command(name)
    if not command:
        raise FileNotFoundError(name)
    lines: list[str] = []

    async def keep(line: str) -> None:
        lines.append(line)

    with tempfile.TemporaryDirectory(prefix="crucible-", ignore_cleanup_errors=True) as empty:
        await run_streaming([*command, *args], stdin=stdin, env=child_env(), cwd=Path(empty), timeout=PATIENCE, on_line=keep,
                            finished=lambda: bool(until) and any(until in line for line in lines), serves=bool(until))  # fmt: skip
    return "\n".join(lines)


async def _claude() -> float | None:
    """`/usage` is answered by the CLI itself. The small model and the single turn are for one too old to know it."""
    said = json.loads(await _run("claude", "-p", "/usage", "--output-format", "json", "--model", "haiku", "--tools", "", "--max-turns", "1",
                                 "--safe-mode", "--strict-mcp-config", "--no-session-persistence"))  # fmt: skip
    return read_claude(said.get("result") or "")


def read_claude(text: str) -> float | None:
    used = [int(n) for n in re.findall(r"^Current (?:session|week \(all models\)):\s*(\d+)% used", text, re.M)]
    return 1 - max(used) / 100 if used else None


async def _gemini() -> float | None:
    return read_gemini(json.loads(await _run("agy", "usage", "--json")))


def read_gemini(said: dict) -> float | None:
    groups = said["command"]["data"]["groups"]
    left = [b["remaining_fraction"] for g in groups if "gemini" in g["name"].lower() for b in g["buckets"] if "remaining_fraction" in b]
    return min(left) if left else None


async def _gpt() -> float | None:
    asks = (
        {"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "crucible", "version": "1"}}},
        {"method": "initialized"}, {"id": 2, "method": "account/rateLimits/read"},
    )  # fmt: skip
    lines = await _run("codex", "app-server", stdin="".join(json.dumps(a) + "\n" for a in asks), until='"id":2')
    answer = next(o for line in lines.splitlines() if (o := json.loads(line)).get("id") == 2)
    return read_gpt(answer["result"])


def read_gpt(result: dict) -> float | None:
    limits, now = result["rateLimits"], time.time()
    windows = [w for w in (limits.get("primary"), limits.get("secondary")) if w]
    used = [0 if (w.get("resetsAt") or now + 1) < now else w["usedPercent"] for w in windows]
    return 1 - max(used) / 100 if used else None


_ASK = {AgentId.CLAUDE: _claude, AgentId.GEMINI: _gemini, AgentId.GPT: _gpt}
