# ADR-0009: One in-flight run per conversation, enforced by Postgres

- Status: Accepted
- Date: 2026-12-12

## Context

NFR-12 allows one in-flight agent run per conversation; a second message while a run is working gets `409 RUN_IN_PROGRESS`. The architecture first planned a Redis lock with a 45 s TTL ([architecture.md §5.3](../architecture.md#53-run-limits-and-loop-protection)).

Every run already writes an `agent_runs` row with `status = 'RUNNING'` before any LLM call (NFR-10), so the lock can live on that row. A Redis lock would be a second source of truth: a run row can say `RUNNING` while the lock has expired, and the Week 2 design review showed what that costs — a run that finishes after its lock expired writes a late reply over a newer one.

Process crashes must not leave a conversation stuck: a `RUNNING` row with no live process behind it has to be recoverable.

## Decision

1. **Lock by constraint.** A partial unique index allows at most one `RUNNING` run per conversation:
   `CREATE UNIQUE INDEX agent_runs_one_running ON agent_runs (conversation_id) WHERE status = 'RUNNING'`.
   The insert of a second run fails, and the API returns `409 RUN_IN_PROGRESS`.
2. **Start and finish lock the conversation row** (`SELECT … FOR UPDATE`), so `seq` is assigned as `MAX(seq) + 1` without races.
3. **Fenced finish.** A run completes with `UPDATE agent_runs … WHERE id = $1 AND status = 'RUNNING'`. If no row changes, the run was taken over: its reply is discarded.
4. **Stale takeover.** A `RUNNING` run older than 45 s is marked `ABORTED` (`error_code = 'STALE'`) and a fallback assistant message is written. This happens first in send, close and replay, and for every conversation at service startup. On shutdown the service aborts its own in-flight runs the same way.
5. **Close is idempotent by state, not by key.** Closing a closed conversation returns the same result, so `POST …/close` takes no `Idempotency-Key`. This is the one exception to AGENTS.md rule 5: the target state is the idempotency key, and the `status` column is the constraint.
6. Redis stays in the stack for rate limits (Week 4) and short-lived caches, not for run locks.

## Consequences

- The lock and the run record cannot disagree; correctness does not depend on Redis being up.
- A crash costs the customer at most 45 s before the conversation is usable again, and they get a fallback reply instead of silence.
- Every finish needs the fencing check, and takeover logic runs in four places (send, close, replay, startup). Integration tests against real Postgres cover each one.
- Under replicas (scaling stage 3), a retry that lands on another replica gets `409` until the first run finishes; the client re-reads the conversation.
