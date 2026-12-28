"""Is there any internet at all? Only asked once at the start and after a model has failed."""

from __future__ import annotations

import asyncio
import re

HOSTS = ("api.anthropic.com", "chatgpt.com", "generativelanguage.googleapis.com")
PATIENCE = 5  # seconds for one look
PAUSE = 15  # seconds between two looks while there is none
# How the CLIs say that they reached nobody. It may be back by the time they give up.
UNREACHED = re.compile(r"ENOTFOUND|ENETUNREACH|EAI_AGAIN|getaddrinfo|can't reach the api|network is unreachable|no internet", re.I)


async def online() -> bool:
    """Opens a connection and says nothing. One answer from anybody is enough."""

    async def reach(host: str) -> bool:
        try:
            async with asyncio.timeout(PATIENCE):
                _, writer = await asyncio.open_connection(host, 443)
        except (OSError, TimeoutError):
            return False
        writer.close()
        return True

    looks = [asyncio.ensure_future(reach(host)) for host in HOSTS]
    try:
        for look in asyncio.as_completed(looks):
            if await look:
                return True
        return False
    finally:
        for look in looks:
            look.cancel()


async def pause(seconds: float) -> None:
    await asyncio.sleep(seconds)
