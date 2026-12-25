"""Turns policy text into vectors (ADR-0011).

Ingestion is a batch job with nobody waiting, so unlike the chat calls (NFR-20) it retries.
Nothing is written until every vector has arrived, so a retry can't duplicate anything.
"""

import asyncio
import hashlib
import json
import logging
import math
import random
import re
from collections.abc import Awaitable, Callable
from typing import Protocol

import httpx2

logger = logging.getLogger(__name__)

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DIMENSIONS = 1024  # kb_chunks.embedding is vector(1024)
BATCH_SIZE = 100
ATTEMPTS = 3
TIMEOUT_SECONDS = 30.0
RETRYABLE = {408, 429, 500, 502, 503, 504}


class EmbeddingUnavailable(Exception):
    """The embedding API failed, timed out or answered with something unusable."""


class Embedder(Protocol):
    model: str

    async def embed_documents(self, title: str, texts: list[str]) -> list[list[float]]:
        """One vector per text, in order. Raises EmbeddingUnavailable."""
        ...

    async def close(self) -> None: ...


class FakeEmbedder:
    """Repeatable vectors from word hashes: texts that share words are similar.

    Lets CI and a first run load the knowledge base without a key. Not a measure of quality.
    """

    model = "fake"

    async def embed_documents(self, title: str, texts: list[str]) -> list[list[float]]:
        return [_hashed_words(f"{title} {text}") for text in texts]

    async def close(self) -> None:
        return None


class GeminiEmbedder:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        http: httpx2.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.model = model
        self._owns_http = http is None
        self._http = http or httpx2.AsyncClient(timeout=TIMEOUT_SECONDS)
        # In a header, never the URL: URLs end up in logs and traces (rule 9).
        self._headers = {"x-goog-api-key": api_key}
        self._sleep = sleep

    async def embed_documents(self, title: str, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start : start + BATCH_SIZE]
            # gemini-embedding-2 has no taskType; this prefix marks the text as a document.
            vectors += await self._embed([f"title: {title} | text: {text}" for text in batch])
        return vectors

    async def close(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def _embed(self, inputs: list[str]) -> list[list[float]]:
        body = {
            "requests": [
                {
                    "model": f"models/{self.model}",
                    "content": {"parts": [{"text": text}]},
                    "outputDimensionality": DIMENSIONS,
                }
                for text in inputs
            ]
        }
        return _vectors(await self._post(body), len(inputs))

    async def _post(self, body: dict) -> httpx2.Response:
        url = f"{BASE_URL}/models/{self.model}:batchEmbedContents"
        for attempt in range(1, ATTEMPTS + 1):
            try:
                resp = await self._http.post(url, json=body, headers=self._headers)
                if resp.status_code < 400:
                    return resp
                reason, retry = f"status {resp.status_code}", resp.status_code in RETRYABLE
            except httpx2.HTTPError as exc:
                reason, retry = type(exc).__name__, True
            logger.warning("embedding attempt %d/%d failed: %s", attempt, ATTEMPTS, reason)
            if not retry or attempt == ATTEMPTS:
                raise EmbeddingUnavailable(reason)
            # 2-3 s, then 4-5 s: the jitter keeps parallel jobs from retrying in step.
            await self._sleep(2**attempt + random.random())  # noqa: S311 - not for security
        raise AssertionError("unreachable")


def _vectors(resp: httpx2.Response, expected: int) -> list[list[float]]:
    try:
        vectors = [item["values"] for item in resp.json()["embeddings"]]
        sizes = [len(vector) for vector in vectors]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise EmbeddingUnavailable("unexpected response shape") from exc
    if sizes != [DIMENSIONS] * expected:
        raise EmbeddingUnavailable("wrong number or size of vectors")
    return vectors


def _hashed_words(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for word in re.findall(r"\w+", text.lower()):
        digest = hashlib.sha256(word.encode()).digest()
        vector[int.from_bytes(digest[:4], "big") % DIMENSIONS] += 1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]
