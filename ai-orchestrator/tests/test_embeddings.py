"""Embedding adapters (ADR-0011) against fake HTTP."""

import json
import math

import httpx2
import pytest

from app.rag.embeddings import DIMENSIONS, EmbeddingUnavailable, FakeEmbedder, GeminiEmbedder

pytestmark = pytest.mark.anyio

KEY = "test-key-not-real"


def gemini(handler, sleeps=None) -> GeminiEmbedder:
    async def sleep(seconds: float) -> None:
        if sleeps is not None:
            sleeps.append(seconds)

    http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return GeminiEmbedder(KEY, "gemini-embedding-2", http=http, sleep=sleep)


def answer(request, dims=DIMENSIONS) -> httpx2.Response:
    n = len(json.loads(request.content)["requests"])
    return httpx2.Response(
        200, json={"embeddings": [{"values": [float(i)] * dims} for i in range(n)]}
    )


async def test_documents_are_sent_in_the_search_document_format():
    seen = {}

    def handler(request):
        seen.update(url=str(request.url), key=request.headers.get("x-goog-api-key"))
        seen["body"] = json.loads(request.content)
        return answer(request)

    vectors = await gemini(handler).embed_documents("Refund Policy", ["first", "second"])

    assert [v[0] for v in vectors] == [0.0, 1.0]  # one vector per text, in order
    assert seen["url"].endswith("/models/gemini-embedding-2:batchEmbedContents")
    assert KEY not in seen["url"]
    assert seen["key"] == KEY
    first = seen["body"]["requests"][0]
    assert first["content"]["parts"] == [{"text": "title: Refund Policy | text: first"}]
    assert first["outputDimensionality"] == DIMENSIONS
    assert first["model"] == "models/gemini-embedding-2"


async def test_more_than_100_texts_are_sent_in_batches():
    sizes = []

    def handler(request):
        sizes.append(len(json.loads(request.content)["requests"]))
        return answer(request)

    vectors = await gemini(handler).embed_documents("T", ["x"] * 230)
    assert sizes == [100, 100, 30]
    assert len(vectors) == 230


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_temporary_failure_is_retried_with_growing_waits(status):
    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        return answer(request) if len(calls) == 3 else httpx2.Response(status)

    assert len(await gemini(handler, sleeps).embed_documents("T", ["x"])) == 1
    assert len(calls) == 3
    assert 0 < sleeps[0] < sleeps[1]


async def test_gives_up_after_three_attempts():
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx2.ConnectError("down")

    with pytest.raises(EmbeddingUnavailable):
        await gemini(handler).embed_documents("T", ["x"])
    assert len(calls) == 3


async def test_bad_request_is_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx2.Response(400)

    with pytest.raises(EmbeddingUnavailable, match="400"):
        await gemini(handler).embed_documents("T", ["x"])
    assert len(calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"embeddings": []},
        {"embeddings": [{"values": [0.1] * 768}]},
        {"embeddings": [{"values": None}]},
        "not json",
    ],
)
async def test_wrong_count_or_size_is_rejected(body):
    def handler(request):
        if isinstance(body, str):
            return httpx2.Response(200, text=body)
        return httpx2.Response(200, json=body)

    with pytest.raises(EmbeddingUnavailable):
        await gemini(handler).embed_documents("T", ["x"])


async def test_fake_embedder_is_repeatable_and_similar_for_shared_words():
    def similarity(a, b):
        return sum(x * y for x, y in zip(a, b, strict=True))

    first, again, other = await FakeEmbedder().embed_documents(
        "Policy", ["refund timelines bank", "refund timelines card", "allergy kitchen nuts"]
    )
    assert [first] == await FakeEmbedder().embed_documents("Policy", ["refund timelines bank"])
    assert len(first) == DIMENSIONS
    assert math.isclose(similarity(first, first), 1.0)
    assert similarity(first, again) > similarity(first, other)
