# Database design

One PostgreSQL 17 instance (with pgvector) hosts **two databases with separate owners**. Each service can connect only to its own database ([ADR-0004](adr/0004-postgres-two-databases-pgvector.md)).

| Database | Owner role | Owned by service | Migrations |
|---|---|---|---|
| `fooddelivery` | `business_app` | business-api | [backend/business-api/migrations/](../backend/business-api/migrations/) |
| `aisupport` | `ai_app` | ai-orchestrator | [ai-orchestrator/migrations/](../ai-orchestrator/migrations/) |

A third role, `analytics_ro`, can connect to `fooddelivery`. It can read only the `analytics.*` views, every transaction it opens is read-only, and statements time out after 5 s. Roles and databases are created by [infrastructure/database/init/01-create-databases.sh](../infrastructure/database/init/01-create-databases.sh).

There are no foreign keys across the two databases. The AI side stores business references as plain IDs (`owner_id`, `subject_order_ref`, `ticket_ref`, `business_ref_id`).

## 1. Business database (`fooddelivery`)

```mermaid
erDiagram
    merchants ||--o{ restaurants : owns
    merchants ||--o{ staff_users : "employs (MERCHANT_STAFF)"
    zones ||--o{ restaurants : located_in
    zones ||--o{ riders : works_in
    restaurants ||--o{ menu_items : sells
    customers ||--o{ orders : places
    restaurants ||--o{ orders : fulfils
    orders ||--|{ order_items : contains
    menu_items ||--o{ order_items : "snapshot of"
    orders ||--o{ order_status_history : "audited by"
    orders ||--o| deliveries : "delivered by"
    riders ||--o{ deliveries : performs
    orders ||--o{ payments : "paid by"
    payments ||--o{ refund_requests : "refunded by"
    orders ||--o{ refund_requests : has
    staff_users ||--o{ refund_requests : decides
    customers ||--o{ support_tickets : raises
    orders ||--o{ support_tickets : about
    orders ||--o{ complaints : about
    support_tickets ||--o| complaints : tracks
```

Cross-cutting tables: `idempotency_keys`, `outbox_events`, `audit_log`, `payment_webhook_events`.

### 1.1 Constraints that enforce correctness

These are the database-level guarantees behind the release-blocking rules in [requirements.md §8](requirements.md#8-release-blocking-defects). Application code checks the same rules, but the database is the last line of defence.

| Guarantee | Mechanism |
|---|---|
| At most one active refund per order | Partial unique index `refund_requests_one_active_per_order ON (order_id) WHERE status NOT IN ('REJECTED','FAILED')` |
| A retried write executes once | `idempotency_keys` primary key `(actor_id, idempotency_key)` plus `request_hash`, inserted in the same transaction as the action |
| Duplicate payment webhook is a no-op | `payment_webhook_events UNIQUE (provider, provider_event_id)` |
| No lost updates on state transitions | `version` column on orders, deliveries, payments, refunds, tickets. Updates use `WHERE id = $1 AND version = $2` |
| Merchant staff belong to exactly one tenant | `CHECK` constraint `staff_tenant_matches_role` |
| Money is never negative or fractional | `bigint` paise with `CHECK (>= 0)` / `CHECK (> 0)` |
| Invalid statuses cannot be stored | `CHECK (status IN (...))` on every status column |
| Events published only for committed changes | `outbox_events` written in the business transaction; relay publishes and sets `published_at` |

Status values are `text` with `CHECK` constraints instead of Postgres enums, so adding a value is a one-line migration with no type rewrite.

### 1.2 Order state machine

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED : restaurant accepts
    PLACED --> CANCELLED : customer (free) / restaurant rejects
    ACCEPTED --> PREPARING
    ACCEPTED --> CANCELLED : with approval
    PREPARING --> READY_FOR_PICKUP
    PREPARING --> CANCELLED : with approval
    READY_FOR_PICKUP --> PICKED_UP : rider
    PICKED_UP --> DELIVERED
    PICKED_UP --> FAILED : delivery failed
    DELIVERED --> [*]
    CANCELLED --> [*]
    FAILED --> [*]
```

Every transition writes a row to `order_status_history` with `actor_type` (`CUSTOMER`, `RESTAURANT`, `RIDER`, `STAFF`, `AI_AGENT`, `SYSTEM`).

### 1.3 Refund state machine

```mermaid
stateDiagram-v2
    [*] --> REQUESTED
    REQUESTED --> APPROVED : policy auto-approves
    REQUESTED --> PENDING_APPROVAL : above threshold
    PENDING_APPROVAL --> APPROVED : staff approves
    PENDING_APPROVAL --> REJECTED : staff rejects
    APPROVED --> PROCESSING : sent to provider
    PROCESSING --> COMPLETED : provider webhook
    PROCESSING --> FAILED : provider webhook
    COMPLETED --> [*]
    REJECTED --> [*]
    FAILED --> [*]
```

### 1.4 Analytics surface

The `analytics` schema holds views that join only the columns analytics needs. They exclude customer names, emails and phone numbers.

| View | Answers |
|---|---|
| `analytics.v_menu_prices` | "Lowest biryani prices", price comparisons |
| `analytics.v_orders` | Cancellation rates, late deliveries by zone, revenue trends |
| `analytics.v_refunds` | Pending refunds, refund reasons by restaurant |
| `analytics.v_rider_performance` | Completion rate by rider and zone |

The query catalogue in business-api maps each `queryId` to a fixed, parameterized SQL statement over these views. The LLM picks a `queryId` and supplies typed parameters. It never writes SQL.

## 2. AI database (`aisupport`)

```mermaid
erDiagram
    conversations ||--o{ messages : contains
    conversations ||--o{ agent_runs : triggers
    messages ||--o| agent_runs : "triggered by"
    agent_runs ||--o{ tool_executions : performs
    tool_executions ||--o| approval_requests : "may wait on"
    conversations ||--o{ approval_requests : tracks
    agent_runs ||--o{ evaluation_scores : "scored by"
    messages ||--o{ feedback : receives
    kb_documents ||--o{ kb_chunks : "split into"
    prompt_versions }o--o{ agent_runs : "used by (ids in JSON)"
```

| Table | Purpose | Notes |
|---|---|---|
| `conversations` | One chat thread | `owner_id` is the JWT `sub`; also the LangGraph `thread_id` |
| `messages` | Every user, assistant, human-agent and system message | `UNIQUE (conversation_id, seq)` orders messages; `UNIQUE (conversation_id, client_message_id)` de-duplicates client retries |
| `agent_runs` | One graph execution per user message | Intent, prompt versions, model, tokens, cost, latency, `trace_id` |
| `tool_executions` | Every tool call in a run | Arguments, masked result, status, latency, attempts, idempotency key |
| `approval_requests` | Agent-side mirror of a business approval | Business API is the source of truth; updated from `refund.events` |
| `prompt_versions` | Versioned prompts and model config | Partial unique index allows exactly one `ACTIVE` version per name; rollback = activate an older version |
| `kb_documents` | Source documents | `checksum` skips unchanged files on re-ingest; `audience` is `customer` or `staff` |
| `kb_chunks` | Retrieval units | `vector(1024)` with HNSW cosine index plus a generated `tsvector` (GIN) for hybrid search |
| `feedback` | Thumbs up/down per message | One rating per user per message |
| `evaluation_scores` | Offline and online eval results per run | `eval_run_id` groups a regression run |

LangGraph's own checkpoint tables are created in `aisupport` by `PostgresSaver.setup()` when the orchestrator starts (Week 5).

### 2.1 Retrieval query shape (Week 3)

```sql
-- Hybrid search: vector and keyword candidates fused with reciprocal rank fusion.
WITH vec AS (
    SELECT id, row_number() OVER (ORDER BY embedding <=> $1) AS r
    FROM kb_chunks
    WHERE audience = ANY($2)            -- customer runs pass '{customer}' only
    ORDER BY embedding <=> $1
    LIMIT 40
), kw AS (
    SELECT id, row_number() OVER (ORDER BY ts_rank(content_tsv, q) DESC) AS r
    FROM kb_chunks, websearch_to_tsquery('english', $3) q
    WHERE content_tsv @@ q AND audience = ANY($2)
    LIMIT 40
)
SELECT c.*, coalesce(1.0 / (60 + vec.r), 0) + coalesce(1.0 / (60 + kw.r), 0) AS score
FROM kb_chunks c
LEFT JOIN vec ON vec.id = c.id
LEFT JOIN kw  ON kw.id  = c.id
WHERE vec.id IS NOT NULL OR kw.id IS NOT NULL
ORDER BY score DESC
LIMIT 8;
```

The `audience` filter is in SQL, so staff-only SOPs cannot reach a customer's prompt even if retrieval ranks them highly.

## 3. Migration workflow

- Tool: [golang-migrate](https://github.com/golang-migrate/migrate). Files are plain SQL named `NNNNNN_description.up.sql`, so they don't depend on either language.
- Locally, the `migrate-business` and `migrate-ai` compose jobs run before their services start.
- Migrations are **forward-only**. Fix a mistake with a new migration, never by editing an applied one.
- Changes to tables that hold data follow **expand → backfill → contract** across separate migrations, so the previous app version keeps working during a deploy.
- golang-migrate sends each file as one multi-statement query, which Postgres runs as a single implicit transaction, so a file applies completely or not at all. `CREATE INDEX CONCURRENTLY` cannot run inside a transaction, so put it **alone** in its own migration file.

```bash
# New migration (no install needed)
docker run --rm -v "$PWD/backend/business-api/migrations:/m" migrate/migrate:v4.20.1 \
  create -dir /m -ext sql -seq add_restaurant_hours
# then delete the generated .down.sql (forward-only)
```
