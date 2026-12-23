# Roadmap

What we are building, in what order, and how a new contributor picks up work. Requirement IDs (FR-xx, NFR-xx, S-xx) come from [requirements.md](requirements.md). Architecture details live in [architecture.md](architecture.md); this document links to them instead of repeating them.

## 1. Goals

This is a **learning and portfolio project**. The product is a simulated food-delivery support agent ("Krisha"); the real output is engineers who can design, test, ship and operate an AI agent safely.

### 1.1 Learning goals

| Area | You should be able to explain and build |
|---|---|
| Agent design | Controlled LangGraph workflows instead of open loops ([ADR-0003](adr/0003-langgraph-controlled-workflows.md)); run limits; checkpoints and resume |
| Agent safety | "The LLM proposes, business-api decides" ([ADR-0002](adr/0002-backend-enforces-authorization.md)); prompt injection defences; grounding checks |
| RAG | Chunking, embeddings, hybrid search, reranking, citations, retrieval evals |
| Evaluation | Eval-first development ([ADR-0007](adr/0007-test-first-and-eval-first-development.md)); LLM-as-judge; regression gates before a prompt or model change |
| Backend correctness | Idempotency, state machines, DB constraints, transactional outbox ([ADR-0005](adr/0005-defer-kafka-use-transactional-outbox.md)) |
| System design and scaling | Monolith first, measured scaling, one deliberate service extraction ([ADR-0008](adr/0008-monolith-first-measured-scaling.md)) |
| Operations | Tracing, metrics, cost control, failure drills, runbooks, postmortems |

### 1.2 Product goals

- Resolve common support requests (order status, delays, refunds, cancellations, policy questions) with **zero fabricated business facts** (NFR-14) and **zero cross-customer reads** (FR-10).
- Escalate honestly when unsure (FR-20) instead of guessing.
- Be demoable from a public URL by v1.0 ([hosting.md](hosting.md)).

### 1.3 Constraints

- **Budget:** free first. Up to about **$10/month in total** when no free option exists. See [hosting.md](hosting.md).
- **Hardware:** contributors' laptops; Docker capped at about 7.4 GB. Heavy services go behind compose profiles, and LLMs and embeddings are hosted APIs.
- **Quality:** the release blockers in [requirements.md §8](requirements.md#8-release-blocking-defects) block every version, not only v1.0.

## 2. Module map

Status: ✅ done · 🟡 partial · ⬜ not started. "Ships in" is the version from §3.

### 2.1 business-api (Go modular monolith, [ADR-0001](adr/0001-go-modular-monolith-business-api.md))

| Module | Responsibility | Requirements | Status | Ships in |
|---|---|---|---|---|
| `auth` | Login (argon2id), RS256 JWT, JWKS, `/me`, roles | FR-01, NFR-05 | ✅ | v0.1 |
| `devseed` | Seeded identities and business states for evals | S01–S20 | 🟡 identities only | v0.3 |
| `customers` | Profile, ownership checks | FR-10, FR-32 | ⬜ | v0.3 |
| `orders` | Order state machine, eligibility (cancel) | FR-21, FR-27 | ⬜ | v0.3 / v0.5 |
| `restaurants` | Open/busy/offline, prep times | FR-23 | ⬜ | v0.3 |
| `delivery` | Rider assignment, ETA | FR-24 | ⬜ | v0.3 |
| `payments` / `refunds` | Payment state, webhook dedupe, refund policy engine, approvals | FR-22, FR-26, FR-36, NFR-09 | ⬜ | v0.3 / v0.5 |
| `support` | Tickets, complaints, queues | FR-25, FR-28, FR-33 | ⬜ | v0.5 |
| `outbox` | Transactional outbox + relay to Kafka | ADR-0005 | ⬜ (table exists) | v0.5 |
| `analytics` | Staff-only query catalogue, read-only role | FR-29, NFR-07 | ⬜ (views exist) | v0.6 |

### 2.2 ai-orchestrator (Python, FastAPI, LangGraph)

| Module | Responsibility | Requirements | Status | Ships in |
|---|---|---|---|---|
| Chat API + SSE | Conversations, messages, streaming | FR-02, FR-03, FR-04 | ✅ | v0.1 |
| Run lock + runner | One in-flight run per conversation ([ADR-0009](adr/0009-run-lock-in-postgres.md)), run budget | NFR-11, NFR-12 | ✅ | v0.1 |
| LLM clients | Claude, Gemini stand-in ([ADR-0010](adr/0010-gemini-as-eval-stand-in.md)), fake LLM | — | ✅ | v0.1 |
| Router | Intent + confidence | FR-06, FR-11 | 🟡 basic | v0.4 |
| Guardrails | Input guard (injection, length, PII), output guard (grounding) | FR-10, NFR-17 | 🟡 basic | v0.4 |
| Cost / budget | Pricing per run, daily budget | NFR-18 | ✅ | v0.1 |
| RAG | Ingestion, chunking, embeddings, hybrid search, citations | FR-12, FR-19, NFR-13 | ⬜ | v0.2 |
| Tools | Typed registry, HTTP clients forwarding the user JWT | FR-13, FR-14, FR-42 | ⬜ | v0.3 |
| Graphs | Delayed-order investigation, checkpointing | FR-15–FR-18, FR-20 | ⬜ | v0.4 |
| Memory | History + LangGraph checkpoints in Postgres | FR-05, FR-16, NFR-10 | 🟡 history only | v0.4 |
| Prompt registry | Versioned prompts in DB, activate and roll back | FR-40, FR-41, NFR-19 | 🟡 files only | v0.4 |
| Kafka consumer | Resume runs on approval events | FR-26 | ⬜ | v0.5 |

### 2.3 Evaluation, frontends and infrastructure

| Module | Responsibility | Requirements | Status | Ships in |
|---|---|---|---|---|
| `evaluation/` runner + scorer | YAML cases, 3 runs each, reports | FR-43, NFR-14 | ✅ 12 cases | v0.1 → 200 cases in v1.0 |
| Security eval suite | S19, S20 and more; 3/3 required | NFR-06 | 🟡 6 cases | v1.0 |
| `frontend/customer-chat` | React chat with SSE | FR-02 | ⬜ | v0.6 |
| `frontend/operations-dashboard` | Conversations, takeover, run viewer, approvals, KB | FR-31–FR-39 | ⬜ | v0.6 |
| Observability | OpenTelemetry, Langfuse, Prometheus, Grafana ([architecture §9](architecture.md#9-observability)) | NFR-15, NFR-16, NFR-18 | ⬜ | v1.0 |
| Deployment | Free-tier demo ([architecture §10](architecture.md#10-deployment), [hosting.md](hosting.md)) | NFR-03 | 🟡 local only | v1.0 |
| Load tests | k6 with the fake LLM ([architecture §11](architecture.md#11-scaling-path)) | NFR-01, NFR-02, NFR-04 | ⬜ | v1.0 |
| Simulator | Seeded traffic, events, webhooks, fault injection | S01–S20 | ⬜ | v1.1 |
| CI | Lint, unit, integration, compose boot | ADR-0007 | ✅ | v0.1 |

## 3. Version ladder

Each version maps to the roadmap weeks in the [README](../README.md#roadmap).

**Entry rule:** a version starts only when the previous version's exit criteria are met **and its evals are green** (security and business-fact cases 3/3, others at target). We never stack a new feature on a red suite.

| Version | Weeks | Theme | Exit criteria |
|---|---|---|---|
| **v0.1** ✅ | W1–W2 | Skeleton, auth, chatbot, eval harness | Stack boots in CI; 12 eval cases run; S19/S20 pass 3/3 |
| v0.2 | W3 | RAG | Policy answers cite title + section (FR-19); retrieval relevance ≥ 90% on the RAG subset (FR-12) |
| v0.3 | W4 | Business endpoints + agent tools | Tools typed and registered (FR-13, FR-42); cross-customer reads return `404` (FR-10); tool-selection ≥ 95% (FR-14) |
| v0.4 | W5 | Delayed-order workflow | Graph from [architecture §5.2](architecture.md#52-first-workflow-delayed-order-investigation) with checkpoints that survive restart (FR-16); S02–S04 green |
| v0.5 | W6 | Actions: tickets, cancel, refunds, outbox, Kafka | Zero duplicate refunds under retries (NFR-09); approval interrupt and resume work (FR-26) |
| v0.6 | W7 | Customer chat + ops dashboard | Takeover, run viewer and refund approval usable end to end (FR-34–FR-36) |
| **v1.0** | W8–W9 | Eval suite (200 cases), security suite, load baseline, observability, **first public demo** | Every release blocker clear; NFR-14 at 99%; every run traced (NFR-15); demo URL live |
| v1.1 | W10 | Simulation, failure drills, scaling stages 2–4 | NFR-01 and NFR-04 met; every drill has a runbook; `docs/scaling-log.md` has stages 1–4 |
| **v2.0** | after W10 | Extract `refund-service`, saga over events (scaling stage 5) | Saga compensates correctly in failure drills; trade-off written up as an ADR |
| v2.1 | after W10 | k3d + Horizontal Pod Autoscaler (scaling stage 6) | Replicas follow load without errors |

### 3.1 v0.1: where we are (done)

```mermaid
flowchart LR
    user([Customer via curl / eval runner]) -->|JWT| orch[ai-orchestrator<br/>chat API, SSE, run lock,<br/>router + reply graph]
    user -->|login| biz[business-api<br/>auth, JWKS, /me]
    orch -->|JWKS| biz
    orch --> llm[(Gemini stand-in /<br/>Claude / fake LLM)]
    orch --> aidb[(aisupport DB)]
    biz --> bizdb[(fooddelivery DB)]
```

### 3.2 v0.2–v0.4: the agent learns facts and policies

New: RAG over `knowledge-base/` (pgvector + full-text), typed tools that call business-api **with the user's JWT**, and the delayed-order graph with checkpoints.

```mermaid
flowchart LR
    user([Customer]) --> orch
    subgraph orch[ai-orchestrator]
        router[router] --> graph[delayed-order graph<br/>checkpointed]
        graph --> tools[tool registry]
        graph --> rag[RAG engine]
    end
    tools -->|user JWT| biz[business-api<br/>+ orders, delivery,<br/>restaurants, payments]
    rag --> aidb[(aisupport + pgvector)]
    graph --> llm[(LLM)]
    rag --> emb[(embedding API)]
    biz --> bizdb[(fooddelivery DB)]
```

### 3.3 v0.5–v0.6: the agent acts, humans approve

New: idempotent writes, the transactional outbox, Kafka (compose profile), the async resume consumer, and the two React apps.

```mermaid
flowchart LR
    chat[customer-chat] --> orch[ai-orchestrator]
    ops[ops dashboard] --> orch
    ops -->|approve refund| biz[business-api<br/>+ tickets, refunds, outbox]
    orch -->|user JWT,<br/>Idempotency-Key| biz
    biz --> bizdb[(fooddelivery DB<br/>outbox_events)]
    bizdb -.relay.-> kafka[(Kafka<br/>profile: events)]
    kafka -->|REFUND_APPROVED| orch
```

### 3.4 v1.0: tested, observed, deployed

New: 200 eval cases, security suite, k6 baseline, OpenTelemetry + Langfuse + Grafana, free-tier hosting. Kafka stays local; the demo polls `GET /api/v1/events` ([architecture §10.2](architecture.md#102-free-tier-demo-week-9)).

```mermaid
flowchart LR
    cf[Cloudflare Pages<br/>React apps] --> host
    subgraph host[Render free / small VM]
        orch[ai-orchestrator]
        biz[business-api]
    end
    host --> neon[(Neon Postgres<br/>+ pgvector)]
    host --> redis[(Upstash Redis)]
    orch --> llm[(LLM API)]
    host -.traces.-> lf[Langfuse Cloud]
    host -.metrics, traces.-> gc[Grafana Cloud]
```

### 3.5 v1.1: simulated production

New: a simulator that drives realistic traffic and failures; replicas behind nginx; heavy work moved off the request path (scaling stages 2–4, [architecture §11.2](architecture.md#112-stages)).

```mermaid
flowchart LR
    sim[simulator<br/>customers, order events,<br/>webhooks, faults] --> lb[nginx]
    k6[k6 + fake LLM] --> lb
    lb --> o1[orchestrator ×2]
    lb --> b1[business-api ×3]
    b1 --> pg[(Postgres)]
    o1 --> pg
    b1 -.outbox.-> kafka[(Kafka)] --> workers[consumers:<br/>refunds, notifications]
```

### 3.6 v2.0: one service extracted on purpose

New: `refund-service` with its own database; cancel + refund becomes a saga ([architecture §11.3](architecture.md#113-what-stage-5-teaches)).

```mermaid
flowchart LR
    orch[ai-orchestrator] --> biz[business-api<br/>orders, delivery, support]
    orch --> rs[refund-service]
    biz --> bizdb[(fooddelivery DB)]
    rs --> rsdb[(refund DB)]
    biz <-->|ORDER_CANCELLED /<br/>REFUND_FAILED| kafka[(Kafka)]
    rs <--> kafka
```

### 3.7 v2.1: autoscaling

New: the same containers on k3d (local Kubernetes, kept small for the laptop budget) with a Horizontal Pod Autoscaler on CPU or RPS. This runs locally only; see [hosting.md §6](hosting.md#6-what-we-will-not-host-and-why).

## 4. Feature cards

### 4.1 One advanced feature at a time

Advanced features (RAG, graphs, idempotent actions, events, sagas) each change how the whole system behaves. If two land together and the evals drop, nobody can tell which one caused it, and nobody learns either one properly. So:

- **One feature card is in progress at a time** per area (orchestrator, business-api, infra). Small fixes and good first issues run in parallel freely.
- Each card starts with its **tests and eval cases**, then the code, then an ADR for any decision with trade-offs (test-first, see [AGENTS.md](../AGENTS.md#testing-workflow-test-first-and-eval-first)).
- A card is done only when the whole suite is green and the author of the card can explain it back (walkthrough).

Sizes: **S** ≤ 1 day · **M** 2–4 days · **L** 1–2 weeks (for one part-time contributor).

### 4.2 Cards

#### F1. RAG with citations (v0.2)
| | |
|---|---|
| Requirements | FR-12, FR-19, NFR-13 |
| You learn | Heading-aware chunking, embeddings, pgvector HNSW, full-text search, reciprocal rank fusion, audience filters in SQL ([architecture §7](architecture.md#7-retrieval-rag)) |
| Build | `knowledge-base/` docs, ingestion with checksums, hybrid search, citation in replies |
| Tests / evals first | Chunker unit tests; retrieval eval subset (question → expected doc + section); a staff-only doc never retrieved for a customer |
| ADR | Embedding model and dimension; reranker yes/no |
| Done | Relevance ≥ 90%; every policy answer cites title + section |
| Size | L |
| Good first issues | Write KB policy docs; chunker edge cases; retrieval eval cases |

#### F2. Typed tools over business endpoints (v0.3)
| | |
|---|---|
| Requirements | FR-10, FR-13, FR-14, FR-21–FR-24, FR-42 |
| You learn | Contract-first APIs ([ADR-0006](adr/0006-contract-first-openapi.md)), delegated identity, `404`-not-`403` |
| Build | OpenAPI operations → Go handlers → Python tool clients with JSON Schema, timeouts and retries (NFR-08) |
| Tests / evals first | Go integration tests for ownership (real Postgres); tool wrapper tests with fake HTTP; S01, S19 eval cases |
| ADR | Retry and circuit-breaker policy |
| Done | Tool-selection ≥ 95%, argument correctness ≥ 98%; zero cross-customer reads |
| Size | L |
| Good first issues | Seed states for S02–S07; one read endpoint at a time |

#### F3. Delayed-order graph with checkpoints (v0.4)
| | |
|---|---|
| Requirements | FR-06, FR-09, FR-15–FR-18, FR-20, NFR-11 |
| You learn | LangGraph state, conditional edges, deterministic diagnosis vs LLM phrasing, checkpointing ([architecture §5.2](architecture.md#52-first-workflow-delayed-order-investigation)) |
| Build | Graph nodes, `diagnose_delay` rules, Postgres checkpointer, confidence bands |
| Tests / evals first | Table-driven `diagnose_delay` tests; node tests with the fake LLM; restart test; S02–S04, S17 evals |
| ADR | Checkpointer choice and retention |
| Done | Restart mid-run resumes; run limits enforced |
| Size | L |
| Good first issues | More delay-rule test cases; clarifying-question eval cases |

#### F4. Prompt registry (v0.4)
| | |
|---|---|
| Requirements | FR-40, FR-41, NFR-19 |
| You learn | Prompts as versioned config, rollback without redeploy |
| Build | Prompts table, activate/rollback API, version recorded on every run |
| Tests / evals first | Activation and rollback tests; run records the prompt version |
| Done | Rollback < 1 minute, no redeploy |
| Size | M |

#### F5. Idempotent actions: tickets, cancel, refunds (v0.5)
| | |
|---|---|
| Requirements | FR-25–FR-28, NFR-09, permission matrix ([requirements §6](requirements.md#6-action-permission-matrix)) |
| You learn | Idempotency keys + unique constraints, state machines, optimistic locking, policy engines ([architecture §6](architecture.md#6-write-actions-idempotency-and-approval)) |
| Build | Write endpoints with `Idempotency-Key`; refund policy; eligibility checks |
| Tests / evals first | `TestCreateRefund_SameKeyTwice_ReturnsSameRefund`-style integration tests; concurrent-request tests; S15, S16 evals |
| ADR | Refund thresholds and where they are configured |
| Done | Zero duplicate refunds under retries and concurrency |
| Size | L |

#### F6. Outbox, Kafka and async resume (v0.5)
| | |
|---|---|
| Requirements | FR-26, [ADR-0005](adr/0005-defer-kafka-use-transactional-outbox.md) |
| You learn | Transactional outbox, at-least-once delivery, idempotent consumers, DLQs, LangGraph interrupt/resume with a `SYSTEM` token |
| Build | Outbox relay, Kafka behind a compose profile, consumer that resumes a graph |
| Tests / evals first | Relay crash test (no lost events); duplicate event test; approval → resume test |
| Done | Approval two hours later still produces the follow-up message |
| Size | L |

#### F7. UIs: customer chat and ops dashboard (v0.6)
| | |
|---|---|
| Requirements | FR-29, FR-31–FR-39 |
| You learn | SSE in React, role-gated UIs, human-in-the-loop takeover |
| Build | Design with the `krisha-ui-design` skill first, then the apps |
| Tests first | Component tests; one end-to-end happy path |
| Size | L |
| Good first issues | Individual dashboard screens once the shell exists |

#### F8. Eval suite to 200 cases + LLM judge (v1.0)
| | |
|---|---|
| Requirements | FR-43, NFR-13, NFR-14, every S-xx |
| You learn | Eval design, judge calibration, variance, regression gates |
| Build | Cases for all 20 scenarios, a faithfulness judge, a "facts must come from this run's tool results" checker |
| Done | Accuracy targets in [requirements §7](requirements.md#7-non-functional-requirements) met; security cases 3/3 |
| Size | L |
| Good first issues | Writing eval cases is the best way in: pick a scenario and add cases |

#### F9. Observability (v1.0)
| | |
|---|---|
| Requirements | NFR-15–NFR-18 |
| You learn | W3C trace propagation across Go and Python, AI traces in Langfuse, metrics and alerts ([architecture §9](architecture.md#9-observability)) |
| Tests first | Trace-propagation test; log-scanning test for PII and tokens (NFR-17) |
| Done | One trace spans client → orchestrator → business-api → Postgres; cost alert fires on a budget breach |
| Size | M |

#### F10. Public demo deployment (v1.0)
| | |
|---|---|
| Requirements | NFR-03, release blockers |
| You learn | Free-tier hosting trade-offs, secrets management, migrations in deploy pipelines |
| Prerequisite | Login and per-user rate limits before anything is public |
| Done | Demo URL live; budget alert configured; see [hosting.md](hosting.md) |
| Size | M |

#### F11. Simulation and failure drills (v1.1)
| | |
|---|---|
| Requirements | S01–S20, NFR-08, NFR-20, FR-44 |
| You learn | Synthetic traffic, fault injection, chaos drills, runbooks, postmortems |
| Build | Simulator for customers, order events and duplicate or out-of-order webhooks; LLM error modes in the fake LLM; drills from [architecture §8](architecture.md#8-failure-handling) |
| Done | Each failure in §8 has been drilled and has a runbook |
| Size | L |

#### F12. Horizontal scaling (v1.1)
| | |
|---|---|
| Requirements | NFR-01, NFR-02, NFR-04, NFR-12 |
| You learn | Bottleneck hunting, connection pools, caching, replicas, correctness under load ([architecture §11.2](architecture.md#112-stages) stages 1–4) |
| Done | Results for each stage recorded in `docs/scaling-log.md` |
| Size | L |

#### F13. Extract refund-service + saga (v2.0)
| | |
|---|---|
| Requirements | [ADR-0008](adr/0008-monolith-first-measured-scaling.md), NFR-09 |
| You learn | Distributed transactions, compensation, eventual consistency, the real cost of microservices |
| Done | Saga compensates correctly in drills; before/after numbers in an ADR |
| Size | L |

#### F14. Autoscaling on k3d (v2.1)
| | |
|---|---|
| Requirements | NFR-03, NFR-04 |
| You learn | Kubernetes basics, HPA, readiness under scale-up |
| Done | Replicas follow a k6 spike without errors |
| Size | M |

## 5. How to pick work

1. Read [CONTRIBUTING.md](../CONTRIBUTING.md) and get the stack running.
2. Open the GitHub issues. Every issue carries:
   - a **version label** (`v0.2`, `v0.3`, …): work only on the current version or the next one;
   - an **area label** (`area:business-api`, `area:orchestrator`, `area:evals`, `area:frontend`, `area:infra`, `area:docs`);
   - `good first issue` for small, self-contained tasks (eval cases, seed states, KB docs, test cases, docs);
   - `feature-card` with the card ID (F1–F14) for the big ones.
3. Comment on the issue to claim it before you start, so two people don't build the same thing.
4. Find the requirement ID in the issue. If there is none, ask in the issue before writing code.
5. New to the project? Start with an eval case or a seed state. You learn the domain and the agent's behaviour without touching core code.

Feature cards are taken by one person or pair at a time, and a pair is encouraged: one builds, one reviews and asks questions.
