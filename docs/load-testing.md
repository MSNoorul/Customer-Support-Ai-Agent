# Load testing

How to run the scaling stages in [architecture.md §11](architecture.md#11-scaling-path) and record what you find. The point is not big numbers. It is to **find the first bottleneck, explain it, fix it, and measure again.**

| Stage | What you do | Lands in |
|---|---|---|
| 1. Baseline | One instance of each service, k6 at 10/25/50/100 VUs | v1.0 (W8) |
| 2. Remove bottlenecks | Slow queries, indexes, pool sizes, Redis caching | v1.0 (W8) |
| 3. Horizontal replicas | `--scale` behind nginx | v1.1 (W10) |
| 4. Work off the request path | Kafka consumers for refunds, notifications, summaries | v0.5 (W6) + v1.1 (W10) |

Stages 5 and 6 (extract a service, autoscaling) come after v1.1 and get their own guide then.

## 1. Rules

- **Always use the fake LLM** (`LLM_PROVIDER=fake`). We are measuring *our* system, not the provider's. A real model would cost money, hit rate limits and add 2–8 s of noise per call. The fake LLM is free and deterministic.
- **The fake LLM needs a realistic delay** (planned setting `FAKE_LLM_LATENCY_MS`, e.g. 800 for the router and 2500 for the reply). Without it, runs finish in milliseconds and locks and connection pools never fill up the way they would in production.
- **Change one thing between runs.** Two changes at once means you can't tell which one helped.
- **Run each profile 3 times** and report the median run. Laptops are noisy: close the browser and IDE indexing while you measure.
- **Write it down** in `docs/scaling-log.md`, even when nothing improved (§6).

## 2. Layout

```
evaluation/load/
  lib/auth.js          # login once per VU, reuse the token
  lib/chat.js          # create conversation, send message, read SSE to the final event
  business-api.js      # tool endpoints only (NFR-01): order, delivery, payment reads
  chat.js              # full chat flow (NFR-02, NFR-04)
  burst.js             # 10 messages in 1 s on one conversation (NFR-12)
  profiles.json        # 10 / 25 / 50 / 100 VU stages
```

Scripts use the eval identities from `evaluation/identities.yaml`. For more than a handful of VUs, `seed-dev` creates numbered load customers (`load-customer-001…100`) so each VU owns its own orders. This matters: 100 VUs on one customer would test the one-run-per-conversation lock, not throughput.

## 3. Running

k6 is a single binary (OSS, free). Install it with `winget install k6` or run it in Docker.

```bash
docker compose up -d --build --wait                 # LLM_PROVIDER=fake in .env

# Tool endpoints only: is business-api fast enough? (NFR-01)
k6 run -e VUS=50 evaluation/load/business-api.js

# Full chat flow at each step of the profile (NFR-02, NFR-04)
k6 run -e PROFILE=baseline evaluation/load/chat.js --summary-export=evaluation/reports/k6-chat.json

# Burst on one conversation (NFR-12)
k6 run evaluation/load/burst.js
```

While k6 runs, watch the containers in a second terminal:

```bash
docker stats --no-stream   # CPU / RAM per container, every few seconds
docker compose exec postgres psql -U postgres -c "select datname, state, count(*) from pg_stat_activity group by 1,2;"
```

## 4. What to measure

| Metric | Where | Target |
|---|---|---|
| p95 / p99 latency of tool endpoints | k6 `http_req_duration{group:tools}`; later Prometheus | p95 < 500 ms (NFR-01) |
| Chat run latency, first token | k6 custom trends `run_ms`, `first_token_ms`; `agent_runs.latency_ms` | p95 < 8 s, first token < 2.5 s (NFR-02); with the fake LLM, subtract its fixed delay to see our overhead |
| Error rate | k6 `http_req_failed`, checks | < 1% at 100 VUs (NFR-04) |
| `409 RUN_IN_PROGRESS` in burst | k6 checks | Exactly one run accepted (NFR-12) |
| CPU and RAM per container | `docker stats` | Below the compose memory limit, no OOM kills |
| Postgres connections and slow queries | `pg_stat_activity`, `pg_stat_statements` | No pool waits; no query > 100 ms at p95 |
| Correctness under load | SQL checks after the run (§5) | Zero duplicates, zero stuck runs |

## 5. Correctness checks after every run

Load bugs are often correctness bugs. Run these after each test. Any non-zero result is a bug, and it is more important than the latency numbers:

```sql
-- aisupport: runs still RUNNING long after the test ended (lock leak)
select count(*) from agent_runs where status = 'RUNNING' and started_at < now() - interval '2 minutes';

-- fooddelivery: more than one active or completed refund per order (release blocker 2), from W6
select order_id, count(*) from refund_requests
 where status not in ('REJECTED', 'FAILED') group by 1 having count(*) > 1;
```

## 6. Reading the results

A typical first baseline looks like this: latency stays flat up to some VU count, then p95 climbs steeply while CPU is *not* at 100%. That knee is a queue somewhere. Common culprits, in the order to check them:

1. **Connection pool exhausted**: requests wait for a DB connection. Look at pool wait metrics and `pg_stat_activity` (many `idle in transaction` is a bug, not a pool size problem).
2. **A slow query**: run `EXPLAIN (ANALYZE, BUFFERS)` on the top query from `pg_stat_statements` and look for sequential scans on `orders` or `messages`.
3. **Lock contention**: many runs waiting on the same rows. Check `pg_locks` joined to `pg_stat_activity`.
4. **The container memory limit**: look for OOM kills in `docker compose events` or `docker inspect`, and for swap use on the host.
5. **Single-threaded hot spot**: one container at 100% of one core, e.g. too few uvicorn workers.

Fix one thing, then rerun the same profile.

## 7. Stage 3: the replica experiment

```bash
docker compose --profile lb up -d --scale business-api=3 --scale ai-orchestrator=2 --wait
k6 run -e PROFILE=baseline -e BASE_URL=http://localhost:8080 evaluation/load/chat.js
```

The `lb` profile (v1.1) adds an nginx container that round-robins to the replicas. The questions to answer:

- Does throughput grow close to linearly with replicas? Where does it stop? (Usually Postgres connections: `replicas × pool size` must stay under `max_connections`.)
- Are there correctness failures that only show up with replicas? Run the §5 checks. A lock or idempotency key held in process memory would show up here, which is why the design keeps all shared state in Postgres or Redis.

## 8. Laptop budget vs the optional VM

The laptop has ~7.4 GB for Docker. The core stack uses about 1.5 GB at its limits. Three business-api plus two orchestrator replicas fit, but k6 itself and Postgres under load compete for the same CPU, so **numbers from the laptop are good for comparing before and after, not for absolute capacity**.

When stage 3 numbers look CPU-bound on the laptop, use the optional VM (one 2–4 vCPU / 4–8 GB instance, ≤ $10/month, see [hosting.md](hosting.md)). Run the stack on the VM and k6 from the laptop, so the load generator doesn't steal CPU from the system under test. Stop the VM after the session so it doesn't use up the monthly budget.

Never load test the free-tier demo: it would hit the provider's limits, not ours, and it may break their terms.

## 9. Recording: `docs/scaling-log.md`

Create the file at stage 1 and add one entry per experiment:

```markdown
## 2027-01-15 — Stage 1 baseline, chat flow

- **Commit:** abc1234 · **Where:** laptop (Docker 7.4 GB) · **LLM:** fake, 800/2500 ms
- **Command:** `k6 run -e PROFILE=baseline evaluation/load/chat.js`
- **Change since last entry:** none (first baseline)

| VUs | RPS | p95 (ms) | p99 (ms) | errors | orch CPU / RAM | biz CPU / RAM | PG conns |
|---|---|---|---|---|---|---|---|
| 10 | | | | | | | |
| 25 | | | | | | | |
| 50 | | | | | | | |
| 100 | | | | | | | |

- **Correctness checks:** stuck runs 0, duplicate refunds 0
- **Bottleneck:** what hit its limit first, and the evidence (a query plan, a graph, a stat)
- **Next change:** the one thing to try next, and why
```
