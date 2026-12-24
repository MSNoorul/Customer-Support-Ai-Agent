"""Loads knowledge-base/ into the KB tables (issue #10, ADR-0011).

    docker compose --profile dev run --rm kb-ingest

Exit codes: 0 loaded, 1 stopped part-way (run it again), 2 invalid files (nothing changed).
"""

import argparse
import asyncio
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path

from psycopg_pool import AsyncConnectionPool

from app.config import Settings
from app.rag.chunker import CHUNKER_VERSION, chunk_markdown
from app.rag.documents import InvalidKnowledgeBase, KbDocument, load_directory
from app.rag.embeddings import Embedder, EmbeddingUnavailable, FakeEmbedder, GeminiEmbedder
from app.rag.repository import ConcurrentIngest, KnowledgeRepository, StoredDocument

logger = logging.getLogger(__name__)


@dataclass
class IngestReport:
    published: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    withdrawn: list[str] = field(default_factory=list)


async def ingest(
    documents: list[KbDocument],
    repo: KnowledgeRepository,
    embedder: Embedder,
    *,
    prefix: str,
    prune: bool,
) -> IngestReport:
    report = IngestReport()
    stored = await repo.stored(prefix)

    # Withdraw first. If embedding fails later, customers must not keep seeing text that was
    # removed or is now staff-only.
    current = {doc.source_uri: doc for doc in documents}
    for uri, old in stored.items():
        removed = prune and uri not in current
        now_staff_only = (
            uri in current and old.audience == "customer" and current[uri].audience == "staff"
        )
        if old.active and (removed or now_staff_only):
            report.withdrawn.append(uri)
    if report.withdrawn:
        await repo.withdraw(report.withdrawn)

    for doc in documents:
        old = stored.get(doc.source_uri)
        if old and _is_current(old, doc, embedder.model):
            report.unchanged.append(doc.source_uri)
            continue
        chunks = chunk_markdown(doc.body)
        vectors = await embedder.embed_documents(
            doc.title, [f"{chunk.section_path}\n{chunk.content}" for chunk in chunks]
        )
        await repo.publish(doc, old.version + 1 if old else 1, chunks, vectors, embedder.model)
        report.published.append(doc.source_uri)
    return report


def _is_current(old: StoredDocument, doc: KbDocument, model: str) -> bool:
    return (
        old.active
        and old.checksum == doc.checksum
        and old.embedding_model == model
        and old.chunker_version == CHUNKER_VERSION
    )


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "gemini":
        assert settings.gemini_api_key is not None  # noqa: S101 - enforced by Settings
        return GeminiEmbedder(settings.gemini_api_key.get_secret_value(), settings.embedding_model)
    return FakeEmbedder()


async def run(folder: Path, prefix: str, prune: bool) -> int:
    try:
        documents = load_directory(folder, prefix)
    except InvalidKnowledgeBase as exc:
        for error in exc.errors:
            logger.error("%s", error)
        return 2
    settings = Settings()
    embedder = build_embedder(settings)
    url = settings.database_url.get_secret_value()
    try:
        async with AsyncConnectionPool(url, min_size=1, max_size=1, open=False) as pool:
            await pool.open(wait=True)
            report = await ingest(
                documents, KnowledgeRepository(pool), embedder, prefix=prefix, prune=prune
            )
    except (EmbeddingUnavailable, ConcurrentIngest) as exc:
        logger.error("stopped: %s: %s. Run the job again.", type(exc).__name__, exc)
        return 1
    finally:
        await embedder.close()
    for name in ("published", "unchanged", "withdrawn"):
        uris = getattr(report, name)
        logger.info("%s: %d %s", name, len(uris), " ".join(uris))
    logger.info("embedding model: %s", embedder.model)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.rag.ingest", description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--prefix", default="knowledge-base", help="start of every source_uri")
    parser.add_argument("--prune", action="store_true", help="withdraw documents with no file")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    # psycopg can't use the Windows default event loop (AGENTS.md).
    loop = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop) as runner:
        return runner.run(run(args.folder, args.prefix, args.prune))


if __name__ == "__main__":
    sys.exit(main())
