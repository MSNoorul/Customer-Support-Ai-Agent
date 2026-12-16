"""Gemini adapter (ADR-0010): same contract as the Claude adapter, against fake HTTP."""

import asyncio
import json

import httpx2
import pytest

from app.llm.base import LLMUnavailable, MalformedOutput
from app.llm.gemini import GeminiLLM

pytestmark = pytest.mark.anyio

KEY = "test-key-not-real"


def llm(handler) -> GeminiLLM:
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return GeminiLLM(KEY, "gemini-router", "gemini-reply", http=http)


def generate(text: str, finish: str = "STOP", **usage) -> dict:
    return {
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}],
        "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 20} | usage,
    }


def sse(*chunks: dict) -> bytes:
    return b"".join(f"data: {json.dumps(c)}\r\n\r\n".encode() for c in chunks)


async def test_classify_constrains_output_to_customer_intents_and_returns_usage():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-goog-api-key")
        seen["body"] = json.loads(request.content)
        return httpx2.Response(
            200, json=generate('{"intent": "ORDER_DELAY", "confidence": 0.9}', thoughtsTokenCount=5)
        )

    result, usage = await llm(handler).classify("system prompt", "my order is late", 3.0)

    assert result.intent == "ORDER_DELAY"
    assert result.confidence == 0.9
    assert usage.model == "gemini-router"
    assert (usage.input_tokens, usage.output_tokens) == (120, 25)  # thinking is billed as output
    assert seen["url"].endswith("/models/gemini-router:generateContent")
    assert seen["key"] == KEY
    body = seen["body"]
    assert body["systemInstruction"]["parts"][0]["text"] == "system prompt"
    assert body["contents"] == [{"role": "user", "parts": [{"text": "my order is late"}]}]
    schema = body["generationConfig"]["responseSchema"]
    intents = schema["properties"]["intent"]["enum"]
    assert "UNAUTHORIZED_REQUEST" in intents
    assert "OPS_ANALYTICS" not in intents  # staff intents stay out of the customer schema


async def test_api_key_is_sent_in_header_never_in_url():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx2.Response(200, json=generate('{"intent": "SMALL_TALK", "confidence": 1}'))

    await llm(handler).classify("s", "hi", 3.0)
    assert KEY not in seen["url"]  # URLs end up in logs and traces


async def test_cached_prompt_tokens_are_counted_as_cache_reads():
    def handler(request):
        return httpx2.Response(
            200,
            json=generate(
                '{"intent": "SMALL_TALK", "confidence": 1}',
                promptTokenCount=1000,
                cachedContentTokenCount=800,
            ),
        )

    _, usage = await llm(handler).classify("s", "hi", 3.0)
    assert (usage.input_tokens, usage.cache_read_tokens) == (200, 800)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("not json", id="not-json"),
        pytest.param('{"intent": "OPS_ANALYTICS", "confidence": 0.9}', id="staff-intent"),
        pytest.param('{"intent": "ORDER_STATUS", "confidence": 7}', id="confidence-out-of-range"),
    ],
)
async def test_classify_unusable_output_raises_malformed(text):
    def handler(request):
        return httpx2.Response(200, json=generate(text))

    with pytest.raises(MalformedOutput):
        await llm(handler).classify("s", "hi", 3.0)


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(generate("", finish="SAFETY"), id="safety-stop"),
        pytest.param(
            {"promptFeedback": {"blockReason": "PROHIBITED_CONTENT"}}, id="prompt-blocked"
        ),
    ],
)
async def test_classify_blocked_response_raises_malformed(payload):
    def handler(request):
        return httpx2.Response(200, json=payload)

    with pytest.raises(MalformedOutput):
        await llm(handler).classify("s", "hi", 3.0)


@pytest.mark.parametrize("status", [400, 429, 500, 503])
async def test_classify_http_error_raises_unavailable(status):
    def handler(request):
        return httpx2.Response(status, json={"error": {"message": "nope"}})

    with pytest.raises(LLMUnavailable):
        await llm(handler).classify("s", "hi", 3.0)


async def test_classify_non_json_200_raises_unavailable():
    # A proxy or captive portal answering for Gemini: the provider is unreachable, not wrong.
    def handler(request):
        return httpx2.Response(200, text="<html>Sign in to the network</html>")

    with pytest.raises(LLMUnavailable):
        await llm(handler).classify("s", "hi", 3.0)


async def test_classify_connection_failure_raises_unavailable():
    def handler(request):
        raise httpx2.ConnectError("down", request=request)

    with pytest.raises(LLMUnavailable):
        await llm(handler).classify("s", "hi", 3.0)


async def test_classify_slower_than_time_limit_raises_unavailable():
    async def handler(request):
        await asyncio.sleep(1)
        return httpx2.Response(200, json=generate('{"intent": "SMALL_TALK", "confidence": 1}'))

    with pytest.raises(LLMUnavailable):
        await llm(handler).classify("s", "hi", 0.05)


async def test_reply_joins_streamed_text_and_takes_usage_from_last_chunk():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse(
                {
                    "candidates": [{"content": {"parts": [{"text": "Your order "}]}}],
                    "usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 2},
                },
                {
                    "candidates": [{"content": {"parts": [{"text": "is on its way. "}]}}],
                    "usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 6},
                },
                {
                    "candidates": [
                        {
                            "content": {"parts": [{"text": "", "thoughtSignature": "abc"}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 300,
                        "candidatesTokenCount": 6,
                        "thoughtsTokenCount": 40,
                    },
                },
            ),
        )

    result = await llm(handler).reply("system", "prompt", 3.0, max_tokens=400)

    assert result.text == "Your order is on its way."
    assert result.usage.model == "gemini-reply"
    assert (result.usage.input_tokens, result.usage.output_tokens) == (300, 46)
    assert result.first_token_ms is not None
    assert "/models/gemini-reply:streamGenerateContent" in seen["url"]
    assert "alt=sse" in seen["url"]
    assert seen["body"]["generationConfig"]["maxOutputTokens"] == 400


async def test_reply_skips_thought_parts():
    def handler(request):
        return httpx2.Response(
            200,
            content=sse(
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "planning the answer", "thought": True},
                                    {"text": "Hello!"},
                                ]
                            },
                            "finishReason": "STOP",
                        }
                    ]
                }
            ),
        )

    result = await llm(handler).reply("s", "p", 3.0, max_tokens=100)
    assert result.text == "Hello!"


async def test_reply_safety_stop_raises_malformed():
    def handler(request):
        return httpx2.Response(
            200,
            content=sse({"candidates": [{"content": {"parts": []}, "finishReason": "SAFETY"}]}),
        )

    with pytest.raises(MalformedOutput):
        await llm(handler).reply("s", "p", 3.0, max_tokens=100)


async def test_reply_http_error_raises_unavailable():
    def handler(request):
        return httpx2.Response(503)

    with pytest.raises(LLMUnavailable):
        await llm(handler).reply("s", "p", 3.0, max_tokens=100)


async def test_reply_no_first_token_in_time_raises_unavailable():
    async def handler(request):
        await asyncio.sleep(1)
        return httpx2.Response(200, content=sse({"candidates": []}))

    with pytest.raises(LLMUnavailable):
        await llm(handler).reply("s", "p", 0.05, max_tokens=100)


async def test_classify_blocked_or_invalid_output_still_reports_billed_usage():
    def handler(request):
        return httpx2.Response(200, json=generate("not json", finish="STOP"))

    with pytest.raises(MalformedOutput) as caught:
        await llm(handler).classify("s", "hi", 3.0)
    assert caught.value.usage is not None
    assert caught.value.usage.input_tokens == 120


async def test_reply_blocked_mid_stream_still_reports_billed_usage():
    def handler(request):
        return httpx2.Response(
            200,
            content=sse(
                {
                    "candidates": [{"content": {"parts": []}, "finishReason": "SAFETY"}],
                    "usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 4},
                }
            ),
        )

    with pytest.raises(MalformedOutput) as caught:
        await llm(handler).reply("s", "p", 3.0, max_tokens=100)
    assert caught.value.usage is not None
    assert caught.value.usage.output_tokens == 4
