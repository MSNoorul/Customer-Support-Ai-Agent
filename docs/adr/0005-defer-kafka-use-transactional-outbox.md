# ADR-0005: Defer Kafka to Week 6; publish events through a transactional outbox

- Status: Accepted
- Date: 2026-12-08

## Context

Kafka is the heaviest local component (a JVM broker, roughly 0.5–1 GB). Nothing needs asynchronous events until refund approvals and run resumption in Week 6. Free-tier hosting has no free managed Kafka.

## Decision

- Weeks 1–5 run without a broker. `outbox_events` exists in the schema from day one.
- From Week 6, business-api writes events to `outbox_events` in the same transaction as the state change. A relay goroutine publishes unpublished rows to Kafka and marks them published (at-least-once delivery).
- Locally, Kafka runs behind a compose profile (`docker compose --profile events up`). It will be Redpanda or Apache Kafka in KRaft mode, whichever fits the memory budget better when measured.
- Consumers deduplicate on `eventId`. A message that fails 3 times goes to `<topic>.dlq`.
- In the deployed demo (`KAFKA_ENABLED=false`) the orchestrator polls `GET /api/v1/events?after=<id>`, which reads the same outbox table. Both modes go through one consumer interface.

## Consequences

- No dual-write bug (an event published for a rolled-back transaction) is possible.
- The demo works without managed Kafka. Kafka-specific behaviour (consumer lag, DLQ, rebalancing) is shown locally and in load tests.
- Polling adds latency (a few seconds) to async notifications in the demo, which is acceptable.
