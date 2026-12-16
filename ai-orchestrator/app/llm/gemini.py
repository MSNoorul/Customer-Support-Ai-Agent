"""Gemini via its REST API: Flash-Lite routes, Flash replies (ADR-0010).

A stand-in for evals while Claude has no credit; the graph only sees the LLMClient contract.
Like the Claude adapter there are no client-side retries (NFR-20), and any API failure
becomes LLMUnavailable. Plain httpx2 instead of Google's SDK keeps the image lean and the
tests on the same MockTransport as the rest of the service.
"""

import asyncio
import json
import logging
import time
from typing import Any, get_args

import httpx2
import pydantic

from app.llm.base import (
    CustomerIntent,
    IntentResult,
    LLMUnavailable,
    MalformedOutput,
    ReplyResult,
    Usage,
)

logger = logging.getLogger(__name__)

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

# Gemini's OpenAPI-style schema: the router can only answer with a customer intent (AS-S01).
INTENT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "intent": {"type": "STRING", "enum": list(get_args(CustomerIntent))},
        "confidence": {"type": "NUMBER"},
    },
    "required": ["intent", "confidence"],
}

# finishReason / blockReason values that mean the model would not answer: the same case as a
# Claude refusal.
BLOCKED = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "OTHER"}


class GeminiLLM:
    def __init__(
        self,
        api_key: str,
        router_model: str,
        reply_model: str,
        *,
        http: httpx2.AsyncClient | None = None,
        base_url: str = BASE_URL,
    ) -> None:
        self._owns_http = http is None
        # The key goes in a header, never the URL: URLs end up in logs and traces.
        self._http = http or httpx2.AsyncClient()
        self._headers = {"x-goog-api-key": api_key}
        self._base_url = base_url
        self._router_model = router_model
        self._reply_model = reply_model

    async def classify(
        self, system: str, prompt: str, time_limit: float
    ) -> tuple[IntentResult, Usage]:
        body = _request(system, prompt, max_tokens=256, thinking="minimal")
        body["generationConfig"] |= {
            "responseMimeType": "application/json",
            "responseSchema": INTENT_SCHEMA,
        }
        url = f"{self._base_url}/models/{self._router_model}:generateContent"
        try:
            async with asyncio.timeout(time_limit):
                resp = await self._http.post(url, json=body, headers=self._headers)
        except TimeoutError as exc:
            raise LLMUnavailable("router timeout") from exc
        except httpx2.HTTPError as exc:
            _log_api_error("router", exc)
            raise LLMUnavailable(type(exc).__name__) from exc
        if resp.status_code >= 400:
            _log_status("router", resp.status_code)
            raise LLMUnavailable(f"status {resp.status_code}")

        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            # Something other than Gemini answered (a proxy or captive portal).
            raise LLMUnavailable("router response was not JSON") from exc
        usage = _usage(self._router_model, data.get("usageMetadata"))
        _raise_if_blocked(data, "router", usage)
        try:
            result = IntentResult.model_validate_json(_text(data))
        except pydantic.ValidationError as exc:
            raise MalformedOutput("router output failed validation", usage) from exc
        return result, usage

    async def reply(
        self, system: str, prompt: str, first_token_timeout: float, max_tokens: int
    ) -> ReplyResult:
        body = _request(system, prompt, max_tokens=max_tokens, thinking="low")
        url = f"{self._base_url}/models/{self._reply_model}:streamGenerateContent"
        started = time.monotonic()
        first_token_ms: int | None = None
        parts: list[str] = []
        last: dict[str, Any] = {}
        usage_meta: dict[str, Any] | None = None
        try:
            async with asyncio.timeout(first_token_timeout) as deadline:
                async with self._http.stream(
                    "POST", url, params={"alt": "sse"}, json=body, headers=self._headers
                ) as resp:
                    if resp.status_code >= 400:
                        _log_status("reply", resp.status_code)
                        raise LLMUnavailable(f"status {resp.status_code}")
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        chunk = json.loads(line[5:])
                        last = chunk
                        usage_meta = chunk.get("usageMetadata") or usage_meta  # cumulative
                        _raise_if_blocked(chunk, "reply", _usage(self._reply_model, usage_meta))
                        if text := _text(chunk):
                            if first_token_ms is None:
                                first_token_ms = int((time.monotonic() - started) * 1000)
                                deadline.reschedule(None)  # the run-level deadline still applies
                            parts.append(text)
        except TimeoutError as exc:
            raise LLMUnavailable("reply first-token timeout") from exc
        except httpx2.HTTPError as exc:
            _log_api_error("reply", exc)
            raise LLMUnavailable(type(exc).__name__) from exc
        except json.JSONDecodeError as exc:
            raise MalformedOutput("reply stream was not JSON") from exc
        if not last:
            raise MalformedOutput("reply stream was empty")
        return ReplyResult(
            "".join(parts).strip(), _usage(self._reply_model, usage_meta), first_token_ms
        )

    async def close(self) -> None:
        if self._owns_http:
            await self._http.aclose()


def _request(system: str, prompt: str, *, max_tokens: int, thinking: str) -> dict[str, Any]:
    return {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            # Same intent as effort=low on Claude: short answers, little reasoning latency.
            "thinkingConfig": {"thinkingLevel": thinking},
        },
    }


def _text(data: dict[str, Any]) -> str:
    """The answer text of the first candidate, without thought summaries."""
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def _raise_if_blocked(data: dict[str, Any], call: str, usage: Usage) -> None:
    block = (data.get("promptFeedback") or {}).get("blockReason")
    candidates = data.get("candidates") or [{}]
    finish = candidates[0].get("finishReason")
    if block or finish in BLOCKED:
        raise MalformedOutput(f"{call} blocked: {block or finish}", usage)


def _usage(model: str, meta: dict[str, Any] | None) -> Usage:
    meta = meta or {}
    cached = int(meta.get("cachedContentTokenCount", 0))
    return Usage(
        model=model,
        input_tokens=int(meta.get("promptTokenCount", 0)) - cached,
        # Thinking tokens are billed at the output rate.
        output_tokens=int(meta.get("candidatesTokenCount", 0))
        + int(meta.get("thoughtsTokenCount", 0)),
        cache_read_tokens=cached,
    )


def _log_status(call: str, status: int) -> None:
    # 4xx other than 408/429 means our request is wrong (a bug), not that Gemini is down.
    level = logging.ERROR if 400 <= status < 500 and status not in (408, 429) else logging.WARNING
    logger.log(level, "gemini %s call failed: status=%s", call, status)


def _log_api_error(call: str, exc: httpx2.HTTPError) -> None:
    logger.warning("gemini %s call failed: %s", call, type(exc).__name__)
