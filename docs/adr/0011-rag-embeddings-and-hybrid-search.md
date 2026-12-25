# ADR-0011: RAG with Gemini embeddings and hybrid search in Postgres

- Status: Accepted
- Date: 2026-12-24

## Context

Policy questions need answers from verified documents, with citations (FR-12, FR-19, NFR-13). `kb_documents` and `kb_chunks` already exist, with a `vector(1024)` column and a full-text index ([ADR-0004](0004-postgres-two-databases-pgvector.md)). All model calls in a run share one 8 s deadline (NFR-20). The laptop has no GPU, so embeddings must be hosted.

## Decision

1. **Embeddings:** `gemini-embedding-2` at 1024 dimensions, called over REST like the chat adapter ([ADR-0010](0010-gemini-as-eval-stand-in.md)). A live check on 2026-12-24 returned normalised 1024-dimension vectors, one per text, in 0.46 to 0.56 s over five calls.
2. **Same model everywhere, different keys:** a free key for development and evals, a paid key for the public demo. Google may use free-tier content to improve its products, so real customer text must not go through a free key.
3. **Fake embedder** for CI and a first run without a key. It tests the wiring, not the quality.
4. **Hybrid search:** vector and keyword results are combined by rank in one SQL query. Keyword search keeps policy answers working when the embedding API is down.
5. **No reranker yet.** It would be a third external call inside the deadline. Add one only if the retrieval eval misses 90%.
6. **Policies are Markdown files in git,** loaded by a one-shot job. Every policy change is reviewed in a pull request.
7. **No migration.** `UNIQUE (source_uri, version)` already stops two jobs from publishing the same version.

## Consequences

- Vectors from different models cannot be compared. Changing the model means loading the knowledge base again, setting the relevance cutoff again and re-running the evals. A different dimension also needs a migration.
- During a model change, policy questions may get the temporary-problem reply until the service restarts.
- A deployment that uses Claude for chat still needs a Gemini key for embeddings.
- Each policy edit needs an ingest run before customers see it.

## Alternatives

| Option | Why not |
|---|---|
| Voyage `voyage-4-lite` | 1024 dimensions by default and a large free allowance, but needs another account. The first choice if Gemini retrieval is not good enough |
| Local `bge-m3` | Free, but too heavy for the laptop |
| Vector search only | Policy answers stop when the embedding API is down |
| Whole knowledge base in the prompt | Works at today's size, but does not meet FR-12 |
