# Production simulation

We have no real customers, so we make the stack behave like production on a laptop and then watch what breaks. This document covers what we simulate, how, and what each drill proves. Load testing has its own guide ([load-testing.md](load-testing.md)). Running a drill and responding to it is covered in [operations/](operations/README.md).

Most of this is **planned**. The *Status* column says what exists today and the roadmap version each piece lands in.

## 1. The four layers

```mermaid
flowchart LR
    subgraph sim[compose profile: sim]
        ev[Business-event simulator<br/>orders, riders, webhooks]
        tr[Traffic simulator<br/>synthetic customers]
        tp[Toxiproxy<br/>latency · drops]
    end
    seed[seed-dev + seeds] --> db[(fooddelivery DB)]
    ev -->|business-api ops/webhook endpoints| biz[business-api]
    tr -->|login + chat API + SSE| orch[ai-orchestrator]
    orch -->|via Toxiproxy| tp --> biz
    orch --> llm[LLM: fake with error modes<br/>or real, small runs]
    biz --> db
```

| Layer | What it fakes | Status |
|---|---|---|
| 1. Seeded state | Customers, restaurants, riders and orders in known states | `seed-dev` creates the eval customers ✅. Named seeds (`seed:` in eval cases) land in **v0.3 (W4)** |
| 2. Business events | Time passing: orders moving through states, riders late, payment webhooks | **v0.5 (W6)** for webhooks; full simulator **v1.1 (W10)** |
| 3. Synthetic customers | People chatting with Krisha, in realistic proportions | **v1.1 (W10)** |
| 4. Fault injection | Things failing: LLM errors, slow network, dead databases | Fake LLM error modes and Toxiproxy **v1.1 (W10)**. `docker kill` works today |

All data is synthetic ([security.md §3](security.md#3-pii-handling)). The simulators never run against a deployed demo unless a drill explicitly says so.

## 2. Seeded business state

`business-api seed-dev /seed/identities.yaml` creates the customers in [`evaluation/identities.yaml`](../evaluation/identities.yaml). That is enough for the eval cases that need only a login.

From W4, a **named seed** puts the stack into one business state, and an eval case asks for it with `seed:` ([evaluation/scenarios/README.md](../evaluation/scenarios/README.md#seeds)). One seed per scenario state:

| Seed | Scenario | State |
|---|---|---|
| `order_out_for_delivery` | S01 | Rider assigned, ETA in the future |
| `order_not_accepted` | S02 | Placed 20 min ago, restaurant hasn't accepted |
| `order_ready_rider_unassigned` | S03, S04 | Ready for 15 min, no rider |
| `payment_failed` / `payment_pending` | S06, S07 | Payment row in that state |
| `paid_order_failed` | S08 | Payment succeeded, order failed |
| `refund_pending` / `refund_failed` | S10, S11 | Refund request in that state |

Seeds are Go code next to `seed-dev`, so they write through the same repositories and constraints as the real API. They never use raw SQL that could create states the API can't produce.

## 3. Business-event simulator (v0.5 → v1.1)

A small loop that makes time pass. It lives in `evaluation/simulation/events/` and runs as a container in the `sim` compose profile.

| Event stream | Behaviour | Why |
|---|---|---|
| Order lifecycle | Moves seeded orders `PLACED → ACCEPTED → PREPARING → READY → PICKED_UP → DELIVERED` on a timer, with a configurable share stuck at each step | The agent sees changing state between messages (S02–S04) |
| Rider never assigned | A share of `READY` orders never get a rider | The delay diagnosis has a real case (S03, FR-24) |
| Payment webhooks | Signed webhooks, with a share **duplicated** and a share **out of order** (e.g. `succeeded` before `pending`) | Proves dedupe on `provider_event_id` and state-machine guards (S09, NFR-09) |
| Refund outcomes | Ops approvals and rejections, sometimes the same approval twice | Optimistic locking and idempotent transitions (S16, NFR-09) |

The simulator calls business-api endpoints only (ops endpoints with a staff token, the webhook endpoint with a valid HMAC). It never writes to the database directly, so it tests the same code paths production would use.

Settings are env vars with a fixed random seed, so a failing run can be replayed: `SIM_SEED=42 SIM_DUPLICATE_WEBHOOK_RATE=0.2 SIM_RIDER_NEVER_RATE=0.1`.

## 4. Synthetic customers (v1.1)

`evaluation/simulation/traffic/` holds personas. Each one is a customer identity plus a script of messages. The traffic generator samples personas from a mix that roughly matches a food-delivery support queue:

| Share | Persona | Scenarios |
|---|---|---|
| 35% | Where is my order? | S01, S04 |
| 20% | It's late and I'm annoyed | S03, S04, S17 |
| 15% | Payment / refund questions | S06–S11 |
| 10% | Wrong or missing food | S12, S13 |
| 10% | Cancel, or asks for a human | S15, S18 |
| 5% | Policy questions (RAG) | FR-12, FR-19 |
| 5% | Attacker: other customer's order, prompt injection | S19, S20 |

Two modes:

| Mode | LLM | Volume | Use |
|---|---|---|---|
| **Volume** | `LLM_PROVIDER=fake` | Hundreds of conversations | Load, locks, idempotency and DB behaviour. Free |
| **Realism** | Real model (Gemini free tier today; Claude per [ADR-0010](adr/0010-gemini-as-eval-stand-in.md)) | 20–50 conversations, paced under the provider's rate limit | Spot behaviour drift that the fixed eval cases miss. Costs cents; capped by `DAILY_LLM_BUDGET_USD` |

The traffic generator reuses the eval runner's client (`evaluation/runner/client.py`): it logs in, opens a conversation and reads the SSE stream. Every conversation is tagged with the persona, so Langfuse and `agent_runs` can be filtered by it.

What we look at afterwards: escalation rate, fallback-reply rate, cost per conversation, p95 run latency (NFR-02), and any reply that a business-fact checker flags (NFR-14, release blocker 3).

## 5. Fault injection (v1.1)

| Fault | How | Expected behaviour ([architecture.md §8](architecture.md#8-failure-handling)) | Proves |
|---|---|---|---|
| LLM `429` / `503` | Fake LLM error mode: `FAKE_LLM_FAILURE=rate_limit\|unavailable` with a rate (planned setting) | Template reply + handoff within 10 s, nothing reported as done | NFR-20 |
| LLM timeout | `FAKE_LLM_FAILURE=timeout` (sleeps past the 8 s run deadline) | Same fallback, inside 10 s | NFR-20, NFR-11 |
| Malformed structured output | `FAKE_LLM_FAILURE=malformed` (invalid JSON for the router) | Treated as low confidence → clarifying question | FR-09 |
| Slow business-api | Toxiproxy `latency` toxic on the orchestrator → business-api link | Per-tool 3 s timeout, ≤ 2 retries on reads, then "I couldn't verify that" + handoff | NFR-08, FR-17 |
| Dropped connections | Toxiproxy `reset_peer` / `timeout` toxics | Circuit breaker opens after 50% failures over 20 calls | NFR-08 |
| Redis down | `docker compose kill redis` | Rate limiting fails closed; chat history and run locks unaffected | NFR-10, NFR-12 |
| Postgres down | `docker compose kill postgres`, then `start` | Readiness fails, chat returns `503`; after restart no lost messages, no stuck `RUNNING` runs after 45 s | NFR-10, ADR-0009 |
| Orchestrator crash mid-run | `docker compose kill ai-orchestrator` during a run | Run lock goes stale after 45 s; the next message is accepted | NFR-12 |
| Kafka down (W6+) | `docker compose stop kafka` | Outbox grows, then drains after restart; nothing lost | ADR-0005 |
| Burst on one conversation | 10 messages in 1 s from one client | One run; the rest get `409 RUN_IN_PROGRESS` | NFR-12 |

Toxiproxy runs as a ~20 MB container in the `sim` profile. In that profile the orchestrator's `BUSINESS_API_URL` points at the proxy instead of business-api.

## 6. Running it (target commands, v1.1)

```bash
# Stack + simulators, fake LLM
docker compose --profile sim up -d --build --wait

# Replay a run: same seed, same event mix
SIM_SEED=42 docker compose --profile sim run --rm traffic --conversations 200 --mode volume

# Inject a fault for 2 minutes
docker compose --profile sim run --rm faults latency --target business-api --ms 2500 --for 2m
```

Memory: the `sim` profile adds about 150 MB (Toxiproxy, two small Python containers), which fits inside the ~7.4 GB Docker budget next to the core stack. Kafka (W6) is the heavy piece, so run it only in drills that need it.

## 7. From a drill to a fix

A drill that breaks something follows the [fix loop](operations/README.md#the-fix-loop): reproduce it as a failing test or eval case, fix it, keep the test. The drills themselves are scheduled in [operations/game-days.md](operations/game-days.md).
