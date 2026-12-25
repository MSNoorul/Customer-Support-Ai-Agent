"""Ingestion against real Postgres: checksum skip, versions, withdrawal, concurrency (issue #10)."""

import asyncio
from dataclasses import replace
from datetime import date

import pytest

from app.rag.documents import KbDocument
from app.rag.embeddings import DIMENSIONS, EmbeddingUnavailable, FakeEmbedder
from app.rag.ingest import ingest
from app.rag.repository import ConcurrentIngest, KnowledgeRepository

pytestmark = pytest.mark.anyio

PREFIX = "knowledge-base"


class CountingEmbedder(FakeEmbedder):
    def __init__(self, model="fake", error=None, barrier=None):
        self.model, self.error, self.barrier, self.calls = model, error, barrier, 0

    async def embed_documents(self, title, texts):
        self.calls += 1
        if self.barrier:
            await self.barrier.wait()
        if self.error:
            raise self.error
        return await super().embed_documents(title, texts)


def doc(name="refund", text="5 to 7 business days", audience="customer") -> KbDocument:
    return KbDocument(
        source_uri=f"{PREFIX}/{name}.md",
        title=name.title(),
        doc_type="POLICY",
        audience=audience,
        effective_from=date(2026, 12, 25),
        body=f"# {name.title()}\n\n## Timelines\n\n{text}\n\n## More\n\nOther text.",
        checksum=f"sum-{text}-{audience}",
    )


@pytest.fixture
async def kb(pool):
    async with pool.connection() as conn:
        await conn.execute("TRUNCATE kb_documents CASCADE")
    return KnowledgeRepository(pool)


async def run(kb, *docs, embedder=None, prune=False):
    return await ingest(list(docs), kb, embedder or CountingEmbedder(), prefix=PREFIX, prune=prune)


async def rows(pool, query):
    async with pool.connection() as conn:
        return await (await conn.execute(query)).fetchall()


async def versions(pool):
    return await rows(
        pool, "SELECT source_uri, version, status FROM kb_documents ORDER BY source_uri, version"
    )


async def live_chunks(pool, audience="customer"):
    found = await rows(
        pool, "SELECT audience, content FROM kb_chunks ORDER BY document_id, chunk_index"
    )
    return [content for aud, content in found if aud == audience]


async def test_document_is_stored_with_sections_audience_and_vectors(kb, pool):
    report = await run(kb, doc())
    assert report.published == ["knowledge-base/refund.md"]
    assert await versions(pool) == [("knowledge-base/refund.md", 1, "ACTIVE")]
    stored = await rows(
        pool,
        "SELECT chunk_index, section_path, audience, embedding_model, vector_dims(embedding),"
        " token_count > 0 FROM kb_chunks ORDER BY chunk_index",
    )
    assert stored == [
        (0, "Refund > Timelines", "customer", "fake", DIMENSIONS, True),
        (1, "Refund > More", "customer", "fake", DIMENSIONS, True),
    ]


async def test_reingest_unchanged_document_does_nothing(kb, pool):
    await run(kb, doc())
    before = await rows(pool, "SELECT id, indexed_at FROM kb_documents")
    embedder = CountingEmbedder()
    report = await run(kb, doc(), embedder=embedder)
    assert report.unchanged == ["knowledge-base/refund.md"]
    assert report.published == []
    assert embedder.calls == 0  # no API cost
    assert await rows(pool, "SELECT id, indexed_at FROM kb_documents") == before


async def test_changed_document_replaces_the_old_version_and_its_chunks(kb, pool):
    await run(kb, doc(text="old text"))
    await run(kb, doc(text="new text"))
    assert await versions(pool) == [
        ("knowledge-base/refund.md", 1, "RETIRED"),
        ("knowledge-base/refund.md", 2, "ACTIVE"),
    ]
    assert await live_chunks(pool) == ["new text", "Other text."]


async def test_new_embedding_model_re_embeds_an_unchanged_document(kb, pool):
    await run(kb, doc())
    report = await run(kb, doc(), embedder=CountingEmbedder(model="other-model"))
    assert report.published == ["knowledge-base/refund.md"]
    assert await rows(pool, "SELECT DISTINCT embedding_model FROM kb_chunks") == [("other-model",)]


async def test_failed_embedding_keeps_the_old_text_live(kb, pool):
    await run(kb, doc(text="old text"))
    with pytest.raises(EmbeddingUnavailable):
        await run(kb, doc(text="new"), embedder=CountingEmbedder(error=EmbeddingUnavailable("x")))
    assert await live_chunks(pool) == ["old text", "Other text."]


async def test_document_made_staff_only_is_withdrawn_even_if_embedding_fails(kb, pool):
    """R4: customers must not keep seeing text that is no longer for them."""
    await run(kb, doc())
    with pytest.raises(EmbeddingUnavailable):
        await run(
            kb,
            doc(audience="staff"),
            embedder=CountingEmbedder(error=EmbeddingUnavailable("429")),
        )
    assert await live_chunks(pool) == []
    await run(kb, doc(audience="staff"))  # the next run recovers
    assert await live_chunks(pool) == []
    assert len(await live_chunks(pool, "staff")) == 2


async def test_removed_document_is_withdrawn_only_with_prune(kb, pool):
    await run(kb, doc("refund"), doc("delivery"))
    assert (await run(kb, doc("refund"))).withdrawn == []
    report = await run(kb, doc("refund"), prune=True)
    assert report.withdrawn == ["knowledge-base/delivery.md"]
    assert ("knowledge-base/delivery.md", 1, "RETIRED") in await versions(pool)
    assert len(await live_chunks(pool)) == 2


async def test_prune_never_touches_documents_outside_its_prefix(kb, pool):
    other = replace(doc("other"), source_uri="knowledge-base-staging/other.md")
    await ingest([other], kb, FakeEmbedder(), prefix="knowledge-base-staging", prune=False)
    report = await run(kb, doc("refund"), prune=True)
    assert report.withdrawn == []
    assert set(await versions(pool)) == {
        ("knowledge-base-staging/other.md", 1, "ACTIVE"),
        ("knowledge-base/refund.md", 1, "ACTIVE"),
    }


async def test_restored_document_gets_a_new_version(kb, pool):
    await run(kb, doc("refund"), doc("delivery"))
    await run(kb, doc("refund"), prune=True)
    await run(kb, doc("refund"), doc("delivery"), prune=True)
    assert [v for v in await versions(pool) if "delivery" in v[0]] == [
        ("knowledge-base/delivery.md", 1, "RETIRED"),
        ("knowledge-base/delivery.md", 2, "ACTIVE"),
    ]


async def test_two_ingests_leave_one_active_version(kb, pool):
    """Both jobs read version 1 before either writes version 2; UNIQUE lets only one through."""
    await run(kb, doc(text="old"))
    barrier = asyncio.Barrier(2)
    results = await asyncio.gather(
        run(kb, doc(text="from A"), embedder=CountingEmbedder(barrier=barrier)),
        run(kb, doc(text="from B"), embedder=CountingEmbedder(barrier=barrier)),
        return_exceptions=True,
    )
    assert sum(isinstance(r, ConcurrentIngest) for r in results) == 1
    assert [v[1:] for v in await versions(pool)] == [(1, "RETIRED"), (2, "ACTIVE")]
    assert len(await live_chunks(pool)) == 2
