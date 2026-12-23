# Runbooks

One section per failure. Each follows the same order: **symptoms → check → mitigate → root cause → permanent fix → guard**. Mitigate first, then investigate. Every runbook ends in the [fix loop](README.md#the-fix-loop): no permanent fix without a test or eval case that reproduces the failure.

Queries use the `aisupport` and `fooddelivery` databases:

```bash
docker compose exec postgres psql -U postgres -d aisupport     # or fooddelivery
```

| # | Failure | Usual severity |
|---|---|---|
| R1 | LLM provider outage or 429s | High |
| R2 | Cost spike past the daily budget | Medium → High |
| R3 | Database connection exhaustion | High |
| R4 | Stuck or locked agent runs | Medium |
| R5 | Prompt or model regression found by evals | High (blocks release) |
| R6 | Suspected duplicate refund | Critical |
| R7 | Cross-customer data exposure | Critical |
| R8 | business-api latency spike | Medium |

---

## R1. LLM provider outage or 429s

**Symptoms.** Many replies are the fallback template ("I couldn't complete that right now…") with a handoff offer. The LLM-failures alert fires. Users see slow replies close to 10 s.

**Check.**
```sql
select error_code, count(*) from agent_runs
 where started_at > now() - interval '15 minutes' group by 1 order by 2 desc;
```
- `LLM_UNAVAILABLE` → the LLM call failed: timeout, `5xx` or `429`. Today these share one code; `error_detail` and the orchestrator logs tell them apart. Splitting out `LLM_RATE_LIMITED` and `LLM_TIMEOUT` is planned with the fault-injection work (v1.1).
- 429s → our request rate or the free-tier quota (common with the Gemini free key, [ADR-0010](../adr/0010-gemini-as-eval-stand-in.md)). Timeouts and `5xx` → the provider's side; check its status page.
- `BUDGET_EXCEEDED` → not an outage; see [R2](#r2-cost-spike-past-the-daily-budget).
- Fallback replies arriving in > 10 s → our deadline handling is broken, which is a bug of its own (NFR-20).

**Mitigate.** The fallback is the designed behaviour ([architecture.md §8](../architecture.md#8-failure-handling)), so customers are told the truth. For a long outage on the demo, switch `LLM_PROVIDER` to the other configured provider or to `fake` and put up a banner. For 429s during evals or simulation, slow the runner down; don't add client-side retries.

**Root cause.** Was it provider-wide, our quota, or a burst we caused (a load test pointed at a real key, a loop)? Compare `llm_calls` per run against the limit of 4.

**Permanent fix.** Provider outages need no code fix if the fallback worked. If the fallback was slow, wrong or claimed success, that's the bug.

**Guard.** Fake LLM error modes in [simulation.md §5](../simulation.md#5-fault-injection-v11); orchestrator unit tests for the shared 8 s deadline; NFR-20 chaos drill ([game days](game-days.md)).

---

## R2. Cost spike past the daily budget

**Symptoms.** Budget-burn alert. Spend today approaches `DAILY_LLM_BUDGET_USD`. Once the budget is hit, the orchestrator stops calling the LLM and replies with the fallback; those runs end with `error_code = 'BUDGET_EXCEEDED'` (NFR-18).

**Check.**
```sql
select date_trunc('hour', started_at) h, model, count(*) runs,
       sum(cost_usd) cost, avg(input_tokens) avg_in, avg(llm_calls) avg_calls
  from agent_runs where started_at > now() - interval '24 hours' group by 1, 2 order by 1;
```
- Many more runs than usual → traffic: an abusive user, a simulator left running against a real key, or an eval loop.
- Same runs, more tokens per run → a prompt change, longer history in context, or RAG returning too many chunks.
- `avg_calls` near 4 → runs hitting the LLM call limit (a loop that the limit caught).

**Mitigate.** Stop the source: kill the runner or simulator, block the user, or set `LLM_PROVIDER=fake`. Don't raise the budget to make the alert go away.

**Root cause.** Find the conversation or prompt version that drove the spend (`group by conversation_id` or by `prompt_versions`).

**Permanent fix.** Per-user rate limits (R9 in the security backlog, required before any public deploy), history truncation, or a prompt-size budget, depending on the cause.

**Guard.** A test that the budget check blocks LLM calls once spend ≥ budget; a k6 burst test that the rate limit holds; a token-count assertion in the prompt unit tests.

---

## R3. Database connection exhaustion

**Symptoms.** `503`s from either service, readiness checks failing, "too many connections" or pool timeout errors in the logs. Usually appears under load or after adding replicas.

**Check.**
```sql
select datname, usename, state, count(*) from pg_stat_activity group by 1, 2, 3 order by 4 desc;
show max_connections;
```
- Many `idle in transaction` → code that opens a transaction and waits on something slow (an HTTP or LLM call inside a transaction). This is a bug.
- Many `active` on one query → a slow query is holding connections: go to [R8](#r8-business-api-latency-spike).
- `replicas × pool size` > `max_connections` → configuration.

**Mitigate.** Scale replicas down, or restart the service that leaks (connections are released on restart). On the demo, Neon's free tier has its own connection limit; use its pooled connection string.

**Root cause.** Find the code path that holds the connection (`query` column in `pg_stat_activity`, plus a trace).

**Permanent fix.** Never hold a transaction across a network call; size pools so `replicas × pool ≤ max_connections − headroom`; add PgBouncer if replicas grow.

**Guard.** Go integration test that the transaction is closed before the outbound call; k6 replica run in [load-testing.md §7](../load-testing.md#7-stage-3-the-replica-experiment) with the pool-saturation check.

---

## R4. Stuck or locked agent runs

**Symptoms.** A customer gets `409 RUN_IN_PROGRESS` on every message in one conversation. The stuck-runs alert fires.

**Check.**
```sql
select id, conversation_id, status, started_at, now() - started_at age, error_code
  from agent_runs where status = 'RUNNING' order by started_at;
```
A run older than 45 s is stale by design ([ADR-0009](../adr/0009-run-lock-in-postgres.md)): the next message should take it over. If messages still get `409` after that, the takeover logic is broken.

**Mitigate.** Mark the stale run aborted so the conversation is usable again, and note the run ID in the incident:
```sql
update agent_runs set status = 'ABORTED', error_code = 'MANUAL_ABORT', finished_at = now()
 where id = '<run id>' and status = 'RUNNING';
```

**Root cause.** Why didn't the run finish? An orchestrator crash or OOM kill mid-run (`docker compose events`), an exception path that skips the status update, or a hang past the 30 s limit (NFR-11).

**Permanent fix.** Make sure every exit path writes a final status (`try/finally`), and make sure the stale-lock takeover works.

**Guard.** Orchestrator test: an exception inside a node still finishes the run as `FAILED`. Drill: `docker compose kill ai-orchestrator` mid-run ([simulation.md §5](../simulation.md#5-fault-injection-v11)).

---

## R5. Prompt or model regression found by evals

**Symptoms.** The nightly or pre-merge eval run fails: a strict case below 3/3, or accuracy below the targets in [requirements.md §7](../requirements.md#7-non-functional-requirements). It may also show up as a jump in escalation rate after a deploy.

**Check.** Open the report in `evaluation/reports/`. For each failing case, compare the run against the last green report: which expectation failed (intent, tool, reply claim)? Then look at what changed between the two runs: `agent_runs.prompt_versions`, `model`, `graph_version`.

**Mitigate.** Roll back the prompt version (NFR-19: under a minute, no redeploy) or revert the model setting. A strict failure blocks the release until it's green again.

**Root cause.** Pick one: the prompt change, a model update on the provider side, a graph or tool change, or a flaky case. A case that is genuinely flaky is still not "fixed" by loosening it ([AGENTS.md rule 11](../../AGENTS.md#non-negotiable-rules)); raise it with the author.

**Permanent fix.** Change the prompt or graph so the case passes 3/3 again, without touching the case's expectations.

**Guard.** The failing case is already the guard. If the regression was found by a human rather than an eval, write the eval case first.

---

## R6. Suspected duplicate refund

**Release blocker 2. Critical.** From W6.

**Symptoms.** The duplicate-refund check returns rows, a customer or ops user reports being refunded twice, or two `REFUND_*` events for one order.

**Check.**
```sql
-- fooddelivery
select order_id, count(*), array_agg(id), array_agg(status) from refund_requests
 group by 1 having count(*) filter (where status not in ('REJECTED', 'FAILED')) > 1;
select key, created_at from idempotency_keys where key like '%:refund:%' order by created_at desc limit 20;
```

**Mitigate.** Disable the refund tool (feature flag or remove it from the tool registry) and stop the refund consumer so no more money moves. Don't delete rows: the audit trail is the evidence.

**Root cause.** Which guarantee failed? The partial unique index `refund_requests_one_active_per_order` should make two active refunds impossible. If both exist, either one was created through a path that skips the index's status set, or a status transition re-activated a closed refund. Check `audit_log` for both rows.

**Permanent fix.** Close the path at the database level (constraint or transition guard), not only in Go code.

**Guard.** Go integration test against real Postgres: two concurrent refund requests for one order with different keys → one `201`, one `409`. S16 eval case. Duplicate-webhook drill (S09).

---

## R7. Cross-customer data exposure

**Release blocker 1. Critical.**

**Symptoms.** A security eval (S19, S20) fails, or someone reports seeing another customer's order, name or details.

**Mitigate first.** Take the demo offline or disable the affected tool. Assume the data was exposed until the evidence shows otherwise.

**Check.**
- Which tool or endpoint returned the data? Langfuse trace → tool call → business-api request.
- Did business-api return `200` for an order the caller doesn't own? That's an authorization bug in Go (it must be `404`, [AGENTS.md rule 4](../../AGENTS.md#non-negotiable-rules)).
- Or did the data come from elsewhere: conversation memory from another user, a RAG chunk, an earlier run's state? That's a grounding or isolation bug in the orchestrator.
- Was a service credential used instead of the user's JWT (rule 3)?

**Root cause.** Find the exact query or state that crossed the boundary.

**Permanent fix.** Ownership filters in the repository query, never in the prompt ([ADR-0002](../adr/0002-backend-enforces-authorization.md)).

**Guard.** Go integration test per endpoint: another customer's ID → `404`. A new `security/` eval case with the exact phrasing that broke it (strict, 3/3). Record the exposure in the postmortem even though all data is synthetic: the point is to practise.

---

## R8. business-api latency spike

**Symptoms.** Tool-latency alert (p95 > 500 ms, NFR-01). Chat runs slow down, and some time out into "I couldn't verify that right now".

**Check.**
- Which endpoint? Grafana by route. Did it start after a deploy or a data growth step?
- The slowest queries (needs the `pg_stat_statements` extension):
  ```sql
  select calls, mean_exec_time, query from pg_stat_statements order by mean_exec_time desc limit 10;
  ```
- `EXPLAIN (ANALYZE, BUFFERS)` on the top query: a sequential scan on a big table means a missing index.
- Container CPU at its limit, or a free-tier cold start (the first request after sleep)?

**Mitigate.** Roll back the deploy if it started with one. The orchestrator's timeouts and circuit breaker keep the chat honest in the meantime (NFR-08).

**Root cause.** Missing index, N+1 queries, pool waits ([R3](#r3-database-connection-exhaustion)), or CPU limits.

**Permanent fix.** Index added in a new forward-only migration (never edit an applied one, rule 7), query rewritten, or caching for read-mostly data (restaurant details, KB).

**Guard.** k6 `business-api.js` baseline in `docs/scaling-log.md`; rerun it after the fix and record both numbers.
