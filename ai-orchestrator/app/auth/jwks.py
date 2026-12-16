"""Public keys from business-api's JWKS endpoint, cached.

Not PyJWKClient: it fetches with blocking urllib (freezing every request on the event loop)
and refetches for every unknown kid, so a flood of made-up kids would hammer business-api
(Week 2 design R5). Here an unknown kid triggers at most one refetch per minute.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx2
import jwt

logger = logging.getLogger(__name__)


class KeySource(Protocol):
    async def key(self, kid: str) -> Any | None: ...


class JwksCache:
    def __init__(
        self,
        url: str,
        http: httpx2.AsyncClient,
        ttl: float = 300.0,
        min_refetch: float = 60.0,
        min_refetch_empty: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._url = url
        self._http = http
        self._ttl = ttl
        self._min_refetch = min_refetch
        self._min_refetch_empty = min_refetch_empty
        self._clock = clock
        self._keys: dict[str, Any] = {}
        self._fetched_at = float("-inf")
        self._attempted_at = float("-inf")
        self._lock = asyncio.Lock()

    async def key(self, kid: str) -> Any | None:
        now = self._clock()
        fresh = now - self._fetched_at < self._ttl
        if kid in self._keys and fresh:
            return self._keys[kid]
        # An unknown kid while the keys are fresh refetches at most once a minute (R5). No keys
        # yet (business-api still starting) or stale keys retry sooner; stale keys keep being
        # served meanwhile, so a JWKS outage doesn't log everyone out.
        gap = self._min_refetch if fresh and self._keys else self._min_refetch_empty
        seen = self._attempted_at
        if now - seen >= gap:
            async with self._lock:
                if self._attempted_at == seen:  # nobody refreshed while we waited for the lock
                    await self._refresh()
        return self._keys.get(kid)

    async def _refresh(self) -> None:
        self._attempted_at = self._clock()
        try:
            resp = await self._http.get(self._url, timeout=2.0)
            resp.raise_for_status()
            keys = {}
            for jwk in resp.json().get("keys", []):
                if jwk.get("kty") == "RSA" and jwk.get("kid"):
                    keys[jwk["kid"]] = jwt.PyJWK(jwk, algorithm="RS256").key
        except (httpx2.HTTPError, ValueError, jwt.PyJWTError):
            logger.warning("jwks refresh failed", exc_info=True)  # keep serving the old keys
            return
        self._keys = keys
        self._fetched_at = self._attempted_at
