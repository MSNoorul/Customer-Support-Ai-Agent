"""Test doubles for the external boundaries only: the LLM and business-api's signing keys."""

import asyncio
import time
from collections.abc import Callable
from uuid import UUID

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.llm.base import IntentResult, LLMUnavailable, ReplyResult, Usage

ALICE = UUID("6f1c2b9e-4d4a-4a3e-9c1e-1f2a3b4c5d6e")
BOB = UUID("0b0b0b0b-0000-4000-8000-000000000000")
KID = "test-kid"

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class StaticKeys:
    """KeySource with one known key (stands in for business-api's JWKS)."""

    def __init__(self, key=None) -> None:
        self._key = (key or _KEY).public_key()

    async def key(self, kid: str):
        return self._key if kid == KID else None


def token(
    sub: UUID | str = ALICE, roles=("CUSTOMER",), key=None, kid=KID, alg="RS256", **claims
) -> str:
    now = int(time.time())
    roles = list(roles) if roles is not None else None
    payload = {
        "sub": str(sub),
        "roles": roles,
        "iss": "business-api",
        "aud": "ai-support",
        "iat": now,
        "exp": now + 900,
        **claims,
    }
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, key or _KEY, algorithm=alg, headers={"kid": kid})


def bearer(**kw) -> dict[str, str]:
    return {"Authorization": f"Bearer {token(**kw)}"}


class ScriptedLLM:
    """Plays the router and the reply model. Each call is recorded."""

    def __init__(
        self,
        intent: str = "SMALL_TALK",
        confidence: float = 0.95,
        reply: str = "Hello! I'm Krisha. How can I help you today?",
        classify_delay: float = 0.0,
        reply_delay: float = 0.0,
        classify_error: Exception | None = None,
        on_classify: Callable[[str], None] | None = None,
        reply_error: Exception | None = None,
    ) -> None:
        self.intent, self.confidence, self.reply_text = intent, confidence, reply
        self.classify_delay, self.reply_delay = classify_delay, reply_delay
        self.classify_error, self.reply_error = classify_error, reply_error
        self.on_classify = on_classify
        self.classify_prompts: list[str] = []
        self.reply_prompts: list[str] = []

    async def classify(self, system: str, prompt: str, time_limit: float):
        self.classify_prompts.append(prompt)
        if self.on_classify:
            await self.on_classify(prompt)
        if self.classify_delay:
            await asyncio.sleep(self.classify_delay)
        if self.classify_error:
            raise self.classify_error
        usage = Usage("claude-haiku-5-5", input_tokens=1200, output_tokens=60)
        return IntentResult(intent=self.intent, confidence=self.confidence), usage

    async def reply(self, system: str, prompt: str, first_token_timeout: float, max_tokens: int):
        self.reply_prompts.append(prompt)
        if self.reply_delay:
            await asyncio.sleep(self.reply_delay)
        if self.reply_error:
            raise self.reply_error
        return ReplyResult(
            self.reply_text, Usage("claude-sonnet-5-5", 2500, 200), first_token_ms=900
        )

    async def close(self) -> None:
        return None


UNAVAILABLE = LLMUnavailable("overloaded")
