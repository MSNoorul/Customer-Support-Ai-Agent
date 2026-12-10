# ADR-0001: Business API as a Go modular monolith

- Status: Accepted
- Date: 2026-12-08

## Context

The original plan proposed Java 21 + Spring Boot with six services (gateway, customer, order, payment, refund, support). Constraints:

- The development laptop has 15 GB RAM with Docker capped at about 7.4 GB, shared with PostgreSQL, Redis, the Python orchestrator, later Kafka, the IDE and a browser.
- The free demo host (Render) gives 512 MB RAM per instance and sleeps idle services. A JVM service is tight there and slow to cold-start. A Go binary uses about 20 MB and starts in under a second.
- The author already works in Go day to day.
- Six services would mean six deployables and network hops before there is any business logic worth splitting.

## Decision

Build one Go service, `business-api`, as a **modular monolith**:

- Standard library `net/http` (Go 1.22+ method routing), `pgx/v5`, `log/slog`. Server stubs generated from OpenAPI with `oapi-codegen` ([ADR-0006](0006-contract-first-openapi.md)).
- One package per domain under `internal/` (`order`, `payment`, `refund`, `restaurant`, `delivery`, `support`, `analytics`, `auth`). A domain package exposes a small service interface; other packages do not touch its tables directly.
- Module boundaries match the original service list, so any module can be extracted into its own service later without redesign.

The AI orchestrator stays in Python, because the LangGraph, RAG and evaluation tooling lives there.

## Consequences

- Positive: low memory, fast startup, one deployable, simple local debugging, transactions across modules (e.g. cancel + refund) stay local.
- Negative: no Spring ecosystem (Security, Data, Resilience4j). We write the auth middleware, repository code and outbox relay ourselves. That suits a learning project, but it is more code.
- Negative: module boundaries are a convention, not a network boundary. We enforce them in code review and keep cross-module calls going through service interfaces.
