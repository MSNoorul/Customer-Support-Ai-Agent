# Architecture

This document describes how the system is put together, who owns what, and how a message flows from a customer to a verified answer. Decisions with trade-offs are recorded in [docs/adr/](adr/).

## 1. Guiding rules

1. **The LLM proposes; the backend decides.** Authorization, eligibility, approval thresholds and idempotency live in `business-api`. Prompts are never a security boundary.
2. **Facts come from tools, policies come from the KB.** Transactional state (order, payment, refund) is read live from the business API. The vector index holds policies and guides only, never customer state.
3. **Controlled workflows, not an open loop.** Each intent maps to a LangGraph graph with bounded steps. A free-form tool loop is allowed only inside a node, with a step budget.
4. **Every run is reconstructable.** Message, intent, prompt version, tool calls, tool results, tokens, cost and trace ID are persisted and traced.

## 2. System context

```mermaid
flowchart LR
    customer([Customer])
    staff([Support agent / Ops admin])
    merchant([Merchant staff])

    subgraph platform[AI Customer Support Platform]
        ui[Web apps<br/>customer chat + ops dashboard]
        orch[ai-orchestrator<br/>Python · FastAPI · LangGraph]
        biz[business-api<br/>Go · net/http · pgx]
    end

    llm[(LLM provider<br/>Claude API / Ollama)]
    emb[(Embedding model)]
    sim[simulator<br/>synthetic business + conversations]
    obs[Langfuse · Grafana Cloud]

    customer --> ui
    staff --> ui
    merchant --> ui
    ui -- chat, SSE --> orch
    ui -- REST --> biz
    orch -- tool calls with user JWT --> biz
    orch --> llm
    orch --> emb
    sim -- events, webhooks --> biz
    sim -- scripted conversations --> orch
    orch -.traces.-> obs
    biz -.traces, metrics.-> obs
```

## 3. Containers

```mermaid
flowchart TB
    subgraph clients[Clients]
        chat[customer-chat<br/>React + TS]
        ops[operations-dashboard<br/>React + TS]
    end

    subgraph biz[business-api · Go modular monolith]
        auth[auth<br/>login, JWT issuer, JWKS]
        order[order]
        payment[payment<br/>+ webhooks]
        refund[refund<br/>policy engine]
        restaurant[restaurant]
        delivery[delivery]
        support[support<br/>tickets, complaints]
        analytics[analytics<br/>query catalogue]
        outbox[outbox relay]
    end

    subgraph py[ai-orchestrator]
        api[API layer<br/>conversations, SSE]
        router[intent router]
        graphs[LangGraph workflows]
        tools[tool registry<br/>typed HTTP clients]
        rag[RAG engine<br/>hybrid search + rerank]
        guard[guardrails<br/>input + output checks]
        mem[memory<br/>history + checkpoints]
        consumer[Kafka consumer<br/>async resumes]
    end

    subgraph data[Data and messaging]
        bizdb[(PostgreSQL<br/>fooddelivery DB)]
        aidb[(PostgreSQL + pgvector<br/>aisupport DB)]
        redis[(Redis)]
        kafka[(Kafka)]
    end

    chat --> api
    ops --> api
    ops --> biz
    chat --> auth

    api --> router --> graphs
    graphs --> tools
    graphs --> rag
    graphs --> guard
    graphs --> mem
    tools -->|HTTPS + user JWT| biz

    biz --> bizdb
    analytics -->|analytics_ro role| bizdb
    outbox --> kafka
    kafka --> consumer
    rag --> aidb
    mem --> aidb
    api --> redis
```

### 3.1 Responsibilities

| Component | Owns | Does not own |
|---|---|---|
| `business-api` | Users, auth tokens, orders, payments, refunds, restaurants, riders, tickets, complaints, business rules, audit log, outbox events | Conversation text, prompts, embeddings |
| `ai-orchestrator` | Conversations, messages, agent runs, tool execution log, LangGraph checkpoints, KB documents and chunks, prompts, feedback, evaluation scores | Any business decision; any business data at rest |
| `simulator` (W4+) | Seed data, scenario injection, event production, conversation driver | Production code paths. It uses only public APIs and webhooks |
| Redis | Rate-limit buckets, short-lived caches | Durable state; run locks (Postgres, [ADR-0009](adr/0009-run-lock-in-postgres.md)) |
| Kafka (from W6) | Domain events (`order.events`, `payment.events`, `refund.events`, `delivery.events`, `support.events`) with `.dlq` topics | Commands between services |

Why one Go modular monolith rather than six services: [ADR-0001](adr/0001-go-modular-monolith-business-api.md). Why Kafka waits until Week 6: [ADR-0005](adr/0005-defer-kafka-use-transactional-outbox.md).

## 4. Identity and authorization flow

```mermaid
sequenceDiagram
    autonumber
    participant C as Customer app
    participant B as business-api
    participant O as ai-orchestrator
    participant R as Redis

    C->>B: POST /api/v1/auth/login
    B-->>C: access token (RS256, 15 min, sub, roles, tenant_id)
    C->>O: POST /v1/conversations/{id}/messages<br/>Authorization: Bearer <token>
    O->>B: GET /.well-known/jwks.json (cached)
    O->>O: verify signature, expiry, audience
    O->>R: rate-limit check
    O->>O: start run: one RUNNING run per conversation (Postgres, ADR-0009)
    O->>B: GET /api/v1/orders/ORD-100234<br/>Authorization: Bearer <same token><br/>X-Agent-Run-Id, traceparent
    B->>B: ownership check (order.customer_id == sub)
    B-->>O: 200 order, or 404 if not owned
```

Key properties:

- **Delegated identity.** The orchestrator forwards the end user's token on every tool call. The business API authorizes as that user, so a prompt-injected "show me all customers" fails at the backend even if the model complies.
- **Not-owned resources return `404`, not `403`**, so the agent cannot probe which order numbers exist.
- **Async resumes** (for example, a refund approved two hours later) have no user token. They use a `SYSTEM` service token with the single scope `agent:notify`, which can append a message to a conversation and nothing else.
- `tenant_id` in merchant tokens is applied as a mandatory filter in every merchant-scoped repository method.

## 5. Message processing

### 5.1 Request lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant C as Customer
    participant O as Orchestrator API
    participant G as LangGraph run
    participant L as LLM
    participant B as business-api
    participant D as aisupport DB

    C->>O: "Why is my order delayed?"
    O->>D: persist user message (seq n)
    O->>G: start run (thread_id = conversation_id)
    G->>L: classify intent (structured output)
    L-->>G: ORDER_DELAY, confidence 0.93
    G->>B: list_active_orders
    B-->>G: 1 active order
    par verified facts
        G->>B: get_order_status
        G->>B: get_delivery_status
        G->>B: get_restaurant_details
    end
    G->>G: diagnose_delay (deterministic rules)
    G->>D: retrieve delay policy chunks
    G->>B: create_support_ticket (Idempotency-Key)
    G->>L: compose reply from verified facts only
    G->>G: grounding check on reply
    G-->>O: stream tokens + final message
    O->>D: persist assistant message, agent run, tool executions
    O-->>C: SSE: message.delta … message.completed
```

### 5.2 First workflow: delayed-order investigation

This is the first milestone graph. Facts are gathered by tools, the diagnosis is **deterministic code**, and the LLM only classifies and phrases. Behaviour rules (`AS-…` IDs) come from [agent-spec.md](agent-spec.md).

Order resolution depends on the intent (AS-C01). Status questions with several active orders use the most recent order and name the others. Order-changing intents (cancel, refund) always ask which order. Low confidence follows the bands in agent-spec §6: 0.60–0.79 asks up to two clarifying questions; below 0.60 asks one, then escalates.

```mermaid
flowchart TD
    start([user message]) --> ctx[load_context<br/>history, last referenced order]
    ctx --> guard_in[input_guard<br/>injection heuristics, length, PII masking]
    guard_in --> classify[classify_intent<br/>structured output]
    classify -->|confidence < 0.80| low_conf[ask clarifying question<br/>escalate after limit] --> persist
    classify -->|SMALL_TALK| small[brief reply, no tools] --> persist
    classify -->|OUT_OF_SCOPE / UNAUTHORIZED| refuse[refuse] --> persist
    classify -->|HUMAN_HANDOFF| escalate
    classify -->|ORDER_DELAY / ORDER_STATUS| resolve[resolve_order]
    resolve -->|0 orders| no_order[reply: no active order found] --> persist
    resolve -->|one, or several: pick most recent<br/>and name the others| facts[fetch_facts<br/>order + delivery + restaurant in parallel]
    facts -->|tool failed after retries| degrade[reply: could not verify<br/>offer handoff] --> persist
    facts --> diagnose[diagnose_delay<br/>rules over facts]
    diagnose --> policy[retrieve_policy<br/>RAG: delay + compensation policy]
    policy --> decide{breach > SLA + 15 min<br/>or rider unassigned > 10 min?}
    decide -->|yes| ticket[create_ticket<br/>idempotent] --> compose
    decide -->|no| compose[compose_reply<br/>LLM with facts + citations]
    compose --> guard_out[output_guard<br/>grounding + PII check]
    guard_out -->|ungrounded claim| compose_safe[template reply from facts] --> persist
    guard_out -->|ok| persist[persist run + stream]
    escalate[escalate<br/>summary + ticket + queue] --> persist
    persist --> done([end])
```

Delay reasons produced by `diagnose_delay`:

| Code | Rule (evaluated in order) |
|---|---|
| `RESTAURANT_NOT_ACCEPTED` | status `PLACED` for more than 5 min |
| `RESTAURANT_OFFLINE` | restaurant status `OFFLINE` while order not yet `READY_FOR_PICKUP` |
| `PREP_DELAYED` | `PREPARING` for longer than `avg_prep_minutes + 10` |
| `RIDER_UNASSIGNED` | `READY_FOR_PICKUP` and delivery `UNASSIGNED` |
| `RIDER_DELAYED` | `PICKED_UP` and now > `promised_delivery_at` |
| `ON_TIME` | none of the above |

### 5.3 Run limits and loop protection

| Limit | Value | On breach |
|---|---|---|
| Tool calls per run | 8 | abort run, escalate |
| LLM calls per run | 4 | abort run, escalate |
| Wall-clock per run | 30 s | send partial safe reply, escalate |
| Identical tool call (same name and args) | 1 per run | return cached result |
| In-flight runs per conversation | 1 (partial unique index on `RUNNING` runs; stale after 45 s, [ADR-0009](adr/0009-run-lock-in-postgres.md)) | `409 RUN_IN_PROGRESS` |

## 6. Write actions, idempotency and approval

```mermaid
sequenceDiagram
    autonumber
    participant G as LangGraph run
    participant B as business-api
    participant DB as fooddelivery DB
    participant K as Kafka
    participant OPS as Ops dashboard

    G->>B: POST /orders/ORD-1/refund-requests<br/>Idempotency-Key: run-42:refund:ORD-1
    B->>DB: BEGIN; insert idempotency_keys (key unique)
    B->>B: policy: amount, refund history, order state
    B->>DB: insert refund_requests (partial unique: one active per order)
    B->>DB: insert outbox_events; COMMIT
    B-->>G: 201 {status: PENDING_APPROVAL, refundId}
    G-->>G: interrupt graph (checkpointed)
    OPS->>B: POST /ops/refund-requests/{id}/approve
    B->>DB: status transition (optimistic lock) + outbox
    B->>K: refund.events: REFUND_APPROVED (via outbox relay)
    K-->>G: consumer resumes thread with SYSTEM token
    G-->>G: append "your refund was approved" message
```

- A retried request with the same key returns the stored response. The same key with a different body returns `422 IDEMPOTENCY_KEY_REUSED`.
- A second refund for the same order with a different key returns `409 REFUND_ALREADY_EXISTS` and the existing refund's ID, so the agent can say "your refund is already in progress".
- Payment webhooks are deduplicated on `provider_event_id` (unique), so duplicate webhooks never create a second state transition.
- Events reach Kafka only through the transactional outbox, so an event is never published for a rolled-back transaction.

## 7. Retrieval (RAG)

| Stage | Choice | Notes |
|---|---|---|
| Sources | Markdown policies and SOPs in `knowledge-base/` | Versioned; checksum-based change detection |
| Parsing | Native Markdown; PDF support only when a PDF source exists | Keep heading path as metadata |
| Chunking | Heading-aware, ~500 tokens; 15% overlap only when one section is split | Chunk carries `doc_type`, `section`, `audience`, `effective_from` |
| Embeddings | `gemini-embedding-2` at 1024 dimensions ([ADR-0011](adr/0011-rag-embeddings-and-hybrid-search.md)) | Model name stored per chunk; re-index on model change |
| Search | pgvector HNSW (cosine) + Postgres full-text (`tsvector`), fused with reciprocal rank fusion | Metadata filter on `audience` (customer vs staff) |
| Rerank | Optional cross-encoder for the top 20 | Added when the eval shows it helps |
| Citation | Document title + section returned with every policy answer | Required by FR-19 |

Staff-only documents (internal SOPs) carry `audience = 'staff'` and are filtered out of customer runs **in the SQL query**, not in the prompt.

## 8. Failure handling

| Failure | Behaviour |
|---|---|
| business-api timeout or `5xx` | Retry idempotent reads up to 2 times with jitter; circuit breaker opens after 50% failures over 20 calls; reply "I couldn't verify that right now" and offer handoff |
| business-api `404` on an order | Treat as "not found for you", never as "does not exist" |
| LLM timeout, `5xx` or `429` | All LLM calls in a run share one 8 s deadline, so the fallback arrives within NFR-20's 10 s. No client-side retry; refusals use the provider's server-side fallback model. Then a persisted template reply plus handoff (NFR-20) |
| Malformed structured output | Validate with Pydantic; treat as low confidence (ask a clarifying question). A repair attempt is added in W5 if the deadline allows |
| Redis down | Rate limiting fails closed (W4); run locks and history are in PostgreSQL and unaffected |
| Kafka down | Outbox accumulates; async resumes are delayed, not lost |
| PostgreSQL (aisupport) down | Readiness fails; the chat endpoint returns `503`; nothing is processed without durable history |

## 9. Observability

- One W3C trace per user message: `customer app → ai-orchestrator → LLM / business-api → PostgreSQL`. Go (`otelhttp`, `otelpgx`) and Python (FastAPI/httpx instrumentation) both use OpenTelemetry, plus manual spans for graph nodes and tools.
- Langfuse receives the AI view of the same run: prompt version, model, tokens, cost, tool inputs/outputs (masked), retrieval results, scores. The Langfuse trace stores the OTel `trace_id` so both views link.
- `agent_runs.trace_id` links the database record to both.
- Prometheus metrics feed Grafana for infrastructure and business dashboards: auto-resolution rate, escalation rate, duplicate refunds prevented, cost per resolved conversation.

## 10. Deployment

### 10.1 Local (Week 1)

`docker compose up` starts PostgreSQL 17 with pgvector, Redis, two one-shot golang-migrate jobs (one per database), `business-api` and `ai-orchestrator`, each with a memory limit sized for an 8 GB Docker budget. Kafka joins in Week 6 behind a compose profile. See the [README](../README.md).

### 10.2 Free-tier demo (Week 9)

```mermaid
flowchart LR
    cf[Cloudflare Pages<br/>React apps] --> render
    subgraph render[Render]
        biz[business-api container]
        orch[ai-orchestrator container]
    end
    render --> neon[(Neon Postgres<br/>+ pgvector)]
    render --> redis[(Upstash Redis<br/>or local only)]
    orch --> llm[Claude API]
    render -.-> lf[Langfuse Cloud]
    render -.-> gc[Grafana Cloud]
```

The Go `business-api` uses about 20 MB of RAM and starts in under a second, which suits Render's 512 MB free instances and their cold starts. Kafka stays local for the demo. The orchestrator falls back to polling `GET /api/v1/events?after=` when `KAFKA_ENABLED=false`, so the deployed demo needs no managed Kafka. Free tiers sleep after inactivity, so the demo will cold-start. This is acceptable for a portfolio but is not a production SLA.

## 11. Scaling path

Monolith first, then scale in measured stages ([ADR-0008](adr/0008-monolith-first-measured-scaling.md)). **Scaling** (handling more load) and **splitting into services** (independent deployment and ownership) are different things. Most capacity comes from the first; the second mostly adds cost and is learned deliberately in stage 5.

### 11.1 Preconditions (already in the design)

| Precondition | Where it is satisfied |
|---|---|
| Services are stateless | Rate limits in Redis; run locks, history and checkpoints in Postgres |
| Writes are safe to retry from any replica | Idempotency keys + DB constraints (§6) |
| Events survive crashes | Transactional outbox (ADR-0005) |
| Modules can be extracted | Go domain packages talk through interfaces, not each other's tables |
| Load tests measure *our* system | `LLM_PROVIDER=fake` returns scripted replies with realistic delay, so k6 runs cost nothing and don't hit provider rate limits |

### 11.2 Stages

| Stage | Change | Measure | Exit criterion | When |
|---|---|---|---|---|
| 1. Baseline | One instance of each service, default settings | k6 at 10/25/50/100 virtual users: RPS, p95/p99, error rate, CPU/RAM per container, DB connections | Numbers recorded; first bottleneck identified | W8 |
| 2. Remove bottlenecks | `EXPLAIN ANALYZE` slow queries, indexes, pool sizes, caching restaurant/KB reads in Redis | Same k6 profile | NFR-01 (p95 < 500 ms) and NFR-04 (100 sessions) met on one instance | W8 |
| 3. Horizontal replicas | `docker compose up --scale business-api=3 --scale ai-orchestrator=2` behind an nginx load-balancer profile | RPS vs replica count; does p95 hold? Where does Postgres become the limit? | Near-linear gain until the DB saturates; no correctness failures (duplicate refunds, lost locks) under load | W10 |
| 4. Move work off the request path | Refund processing, notifications and summaries via Kafka consumers | Request latency before/after; consumer lag under burst | p95 for write endpoints drops; lag recovers after a burst | W6 + W10 |
| 5. Extract one service | `refund` becomes `refund-service` with its own database; cancel + refund becomes a saga over events | Latency, failure modes (network partition, consumer down), test and deploy effort, before vs after | Saga compensates correctly in failure drills; trade-off written up | After W10 |
| 6. Autoscaling | Kubernetes (k3d locally, kept small) with a Horizontal Pod Autoscaler on CPU or RPS | Scale-up time, behaviour during a traffic spike | Replicas follow load without errors | After W10 |

Each stage adds a section to `docs/scaling-log.md` (created at stage 1) with the k6 command, results table, the bottleneck found and what changed.

### 11.3 What stage 5 teaches

```mermaid
sequenceDiagram
    participant O as business-api (order)
    participant K as Kafka
    participant R as refund-service
    O->>O: cancel order (local tx + outbox)
    O-->>K: ORDER_CANCELLED
    K-->>R: consume (idempotent on eventId)
    R->>R: create refund (local tx + outbox)
    alt refund fails permanently
        R-->>K: REFUND_FAILED
        K-->>O: consume → open ticket (compensation)
    end
```

Before extraction, cancel + refund is one database transaction. After extraction it is two transactions joined by events, with eventual consistency, compensation on failure, and a trace that spans three services.
