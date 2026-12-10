# ADR-0004: One PostgreSQL instance, two databases, pgvector for retrieval

- Status: Accepted
- Date: 2026-12-08

## Context

We need transactional business data, AI conversation and run data, and vector search. A separate vector database (Qdrant, Weaviate) would be another container on a memory-limited laptop and another free-tier account. Mixing AI tables into the business schema would let the orchestrator bypass the business API.

## Decision

- One PostgreSQL 17 instance with the pgvector extension (`pgvector/pgvector:pg17` locally, Neon in the demo).
- Two databases with different owner roles: `fooddelivery` (business_app) and `aisupport` (ai_app). `PUBLIC` cannot connect to either. Each service's credentials work only on its own database.
- A read-only `analytics_ro` role sees only the `analytics.*` views (read-only transactions, 5 s statement timeout).
- Hybrid retrieval in SQL: HNSW cosine index plus a generated `tsvector` with GIN, fused with reciprocal rank fusion.
- Embedding dimension is fixed at 1024 in the column type. Changing the embedding model means a migration plus a re-index.

## Consequences

- One backup, one connection string per service, no extra infrastructure.
- Splitting into two physical instances later only changes connection strings, because nothing joins across databases.
- pgvector is enough at this scale (thousands of chunks). Revisit if the corpus grows beyond a few million chunks.
