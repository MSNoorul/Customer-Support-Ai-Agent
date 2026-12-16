"""Claude via the official SDK: Haiku routes, Sonnet replies (Week 2 design §1.5).

No client-side retries: every call sits inside the run's 8 s LLM deadline, so a retry would
push the fallback past NFR-20's 10 s. Any API failure becomes LLMUnavailable.
"""

import asyncio
import logging
import time

import anthropic
import pydantic
from anthropic import AsyncAnthropic

from app.llm.base import IntentResult, LLMUnavailable, MalformedOutput, ReplyResult, Usage

logger = logging.getLogger(__name__)

# Sonnet 5.5 supports the server-side refusal fallback; "default" routes by refusal category.
REFUSAL_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicLLM:
    def __init__(self, api_key: str, router_model: str, reply_model: str) -> None:
        self._client = AsyncAnthropic(api_key=api_key, max_retries=0)
        self._router_model = router_model
        self._reply_model = reply_model

    async def classify(
        self, system: str, prompt: str, time_limit: float
    ) -> tuple[IntentResult, Usage]:
        try:
            resp = await self._client.messages.parse(
                model=self._router_model,
                max_tokens=256,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": prompt}],
                output_format=IntentResult,
                output_config={"effort": "low"},
                thinking={"type": "disabled"},  # classification needs no reasoning; saves latency
                timeout=time_limit,
            )
        except pydantic.ValidationError as exc:
            raise MalformedOutput("router output failed validation") from exc
        except anthropic.APIError as exc:
            _log_api_error("router", exc)
            raise LLMUnavailable(type(exc).__name__) from exc
        usage = _usage(self._router_model, resp.usage)
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            raise MalformedOutput(f"router stop_reason={resp.stop_reason}", usage)
        return resp.parsed_output, usage

    async def reply(
        self, system: str, prompt: str, first_token_timeout: float, max_tokens: int
    ) -> ReplyResult:
        started = time.monotonic()
        first_token_ms: int | None = None
        parts: list[str] = []
        try:
            async with asyncio.timeout(first_token_timeout) as deadline:
                async with self._client.beta.messages.stream(
                    model=self._reply_model,
                    max_tokens=max_tokens,
                    system=[
                        {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
                    ],
                    messages=[{"role": "user", "content": prompt}],
                    output_config={"effort": "low"},
                    betas=[REFUSAL_FALLBACK_BETA],
                    fallbacks="default",
                ) as stream:
                    async for text in stream.text_stream:
                        if first_token_ms is None:
                            first_token_ms = int((time.monotonic() - started) * 1000)
                            deadline.reschedule(None)  # the run-level deadline still applies
                        parts.append(text)
                    final = await stream.get_final_message()
        except TimeoutError as exc:
            raise LLMUnavailable("reply first-token timeout") from exc
        except anthropic.APIError as exc:
            _log_api_error("reply", exc)
            raise LLMUnavailable(type(exc).__name__) from exc
        if final.stop_reason == "refusal":
            raise MalformedOutput("reply refused", _usage(self._reply_model, final.usage))
        return ReplyResult(
            "".join(parts).strip(), _usage(self._reply_model, final.usage), first_token_ms
        )

    async def close(self) -> None:
        await self._client.close()


def _usage(model: str, usage: object) -> Usage:
    def n(name: str) -> int:
        return int(getattr(usage, name, 0) or 0)

    return Usage(
        model=model,
        input_tokens=n("input_tokens"),
        output_tokens=n("output_tokens"),
        cache_read_tokens=n("cache_read_input_tokens"),
        cache_write_tokens=n("cache_creation_input_tokens"),
    )


def _log_api_error(call: str, exc: anthropic.APIError) -> None:
    status = getattr(exc, "status_code", None)
    # 4xx other than 408/429 means our request is wrong (a bug), not that Claude is down.
    level = (
        logging.ERROR
        if status and 400 <= status < 500 and status not in (408, 429)
        else logging.WARNING
    )
    logger.log(level, "claude %s call failed: %s status=%s", call, type(exc).__name__, status)
