# ADR-0008: Monolith first; scale in measured stages; extract one service on purpose

- Status: Accepted
- Date: 2026-12-10

## Context

A goal of the project is to learn how systems scale. Splitting into microservices early is often mistaken for scaling. In practice, splitting adds network calls, partial failures and distributed transactions, and usually *lowers* performance. Most capacity gains come from removing bottlenecks and running more replicas of a stateless service.

## Decision

- Keep `business-api` a modular monolith ([ADR-0001](0001-go-modular-monolith-business-api.md)) and the AI orchestrator a separate service. The orchestrator is already separate because its workload is very different: slow LLM calls and long SSE connections.
- Scale in the stages in [architecture.md §11](../architecture.md#11-scaling-path). Each stage is load-tested with k6, and the before/after numbers are recorded in `docs/scaling-log.md`.
- Extract exactly **one** module, `refund`, into its own service, deliberately, after stages 1–4. Measure what changes (latency, failure modes, test and deploy effort) and document the trade-off.
- A module earns extraction only with a measured reason: a different scaling profile, independent deploy needs, failure isolation, or separate ownership.

## Consequences

- The author learns scaling from evidence: what broke first, what each change bought, and what splitting cost.
- Preconditions must hold from day one: stateless services, shared state in Postgres or Redis, idempotent writes, outbox events, and module boundaries kept through interfaces.
- The refund extraction turns "cancel + refund" from one database transaction into a saga. That is more complex, and it is exactly the lesson.
