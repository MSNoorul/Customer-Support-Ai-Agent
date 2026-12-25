"""SQL for the knowledge base (aisupport database).

Each document is replaced in one transaction, so a search sees the old version or the new one,
never both and never neither. The new version number is read before embedding starts: when two
jobs run at once, UNIQUE (source_uri, version) lets only the first one publish.
"""

from dataclasses import dataclass

import psycopg
from psycopg.rows import class_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.rag.chunker import CHUNKER_VERSION, Chunk
from app.rag.documents import KbDocument


@dataclass(frozen=True)
class StoredDocument:
    """The newest stored version of one source file."""

    source_uri: str
    version: int
    active: bool
    audience: str
    checksum: str
    embedding_model: str | None
    chunker_version: int | None


class ConcurrentIngest(Exception):
    """Another job published this version first. Nothing was changed; run the job again."""


class KnowledgeRepository:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def stored(self, prefix: str) -> dict[str, StoredDocument]:
        """The newest version of every document under `prefix/`, by source_uri."""
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=class_row(StoredDocument))
            await cur.execute(
                """SELECT DISTINCT ON (source_uri)
                          source_uri, version, status = 'ACTIVE' AS active, audience, checksum,
                          metadata->>'embedding_model' AS embedding_model,
                          (metadata->>'chunker_version')::int AS chunker_version
                   FROM kb_documents
                   WHERE starts_with(source_uri, %s)
                   ORDER BY source_uri, version DESC""",
                (f"{prefix}/",),
            )
            return {row.source_uri: row for row in await cur.fetchall()}

    async def withdraw(self, source_uris: list[str]) -> None:
        """Stop these documents from being found, in one transaction."""
        async with self._pool.connection() as conn, conn.transaction():
            await _retire(conn, source_uris)

    async def publish(
        self,
        doc: KbDocument,
        version: int,
        chunks: list[Chunk],
        vectors: list[list[float]],
        embedding_model: str,
    ) -> None:
        metadata = {"embedding_model": embedding_model, "chunker_version": CHUNKER_VERSION}
        try:
            async with self._pool.connection() as conn, conn.transaction():
                await _retire(conn, [doc.source_uri])
                cur = await conn.execute(
                    """INSERT INTO kb_documents
                           (title, source_uri, doc_type, audience, version, checksum, status,
                            effective_from, metadata, indexed_at)
                       VALUES (%s, %s, %s, %s, %s, %s, 'ACTIVE', %s, %s, now())
                       RETURNING id""",
                    (
                        doc.title,
                        doc.source_uri,
                        doc.doc_type,
                        doc.audience,
                        version,
                        doc.checksum,
                        doc.effective_from,
                        Jsonb(metadata),
                    ),
                )
                document_id = (await cur.fetchone())[0]
                await conn.cursor().executemany(
                    """INSERT INTO kb_chunks
                           (document_id, chunk_index, section_path, content, token_count,
                            audience, embedding_model, embedding)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector)""",
                    [
                        (
                            document_id,
                            index,
                            chunk.section_path,
                            chunk.content,
                            chunk.token_count,
                            doc.audience,
                            embedding_model,
                            str(vector),
                        )
                        for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
                    ],
                )
        except psycopg.errors.UniqueViolation as exc:
            if exc.diag.constraint_name == "kb_documents_source_uri_version_key":
                raise ConcurrentIngest(doc.source_uri) from exc
            raise


async def _retire(conn: psycopg.AsyncConnection, source_uris: list[str]) -> None:
    """The row stays as history; the chunks go, so retired text can't fill up search results."""
    await conn.execute(
        """WITH retired AS (
               UPDATE kb_documents SET status = 'RETIRED'
               WHERE source_uri = ANY(%s) AND status = 'ACTIVE' RETURNING id)
           DELETE FROM kb_chunks WHERE document_id IN (SELECT id FROM retired)""",
        (source_uris,),
    )
