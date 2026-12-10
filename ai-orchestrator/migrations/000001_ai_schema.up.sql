-- AI platform schema: conversations, agent execution, knowledge base, prompts, quality.
-- References to business entities (customer, order, ticket, refund) are plain IDs:
-- the business database is a separate database owned by business-api.

-- The vector extension is created by the superuser in infrastructure/database/init;
-- this is a no-op there and keeps the migration self-contained on hosted Postgres.
CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------------------
-- Conversations
-- ---------------------------------------------------------------------------

CREATE TABLE conversations (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_type         text NOT NULL CHECK (owner_type IN ('CUSTOMER', 'STAFF')),
    owner_id           uuid NOT NULL,               -- JWT sub
    tenant_id          uuid,                        -- set for merchant staff
    channel            text NOT NULL DEFAULT 'WEB' CHECK (channel IN ('WEB', 'OPS_DASHBOARD', 'SIMULATOR')),
    status             text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'ESCALATED', 'HUMAN', 'CLOSED')),
    language           text NOT NULL DEFAULT 'en',
    subject_order_ref  text,                        -- last order the conversation is about, e.g. ORD-100234
    ticket_ref         text,                        -- business ticket number once escalated
    assigned_staff_id  uuid,                        -- human agent after takeover
    summary            text,                        -- generated on escalation / close
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    closed_at          timestamptz
);
CREATE INDEX conversations_owner_idx ON conversations (owner_id, updated_at DESC);
CREATE INDEX conversations_status_idx ON conversations (status, updated_at DESC) WHERE status <> 'CLOSED';

CREATE TABLE messages (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id    uuid NOT NULL REFERENCES conversations (id),
    seq                integer NOT NULL,
    role               text NOT NULL CHECK (role IN ('USER', 'ASSISTANT', 'HUMAN_AGENT', 'SYSTEM')),
    author_id          uuid,                        -- user or staff ID; NULL for ASSISTANT/SYSTEM
    content            text NOT NULL,
    client_message_id  text,                        -- client-generated, de-duplicates resubmits
    agent_run_id       uuid,                        -- the run that produced (ASSISTANT) or consumed (USER) it
    citations          jsonb NOT NULL DEFAULT '[]', -- [{documentId, title, section, chunkId}]
    metadata           jsonb NOT NULL DEFAULT '{}', -- intent, sentiment, language
    created_at         timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, seq),
    UNIQUE (conversation_id, client_message_id)
);

-- ---------------------------------------------------------------------------
-- Prompts (referenced by agent runs)
-- ---------------------------------------------------------------------------

CREATE TABLE prompt_versions (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name          text NOT NULL,                    -- e.g. 'intent_router', 'compose_reply'
    version       integer NOT NULL,
    template      text NOT NULL,
    model_config  jsonb NOT NULL,                   -- {model, temperature, max_tokens}
    status        text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'ACTIVE', 'RETIRED')),
    eval_summary  jsonb,                            -- results of the eval run that gated activation
    created_by    uuid,
    created_at    timestamptz NOT NULL DEFAULT now(),
    activated_at  timestamptz,
    UNIQUE (name, version)
);
-- Exactly one active version per prompt name; rollback = activate an older version.
CREATE UNIQUE INDEX prompt_versions_one_active ON prompt_versions (name) WHERE status = 'ACTIVE';

-- ---------------------------------------------------------------------------
-- Agent execution
-- ---------------------------------------------------------------------------

CREATE TABLE agent_runs (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id     uuid NOT NULL REFERENCES conversations (id),
    trigger_message_id  uuid REFERENCES messages (id),
    graph_name          text NOT NULL,              -- e.g. 'delayed_order'
    graph_version       text NOT NULL,              -- git SHA or semver of the graph code
    prompt_versions     jsonb NOT NULL DEFAULT '{}',-- {"intent_router": 3, "compose_reply": 5}
    model               text NOT NULL,
    status              text NOT NULL CHECK (status IN (
                            'RUNNING', 'COMPLETED', 'FAILED', 'INTERRUPTED', 'ESCALATED', 'ABORTED')),
    intent              text,
    intent_confidence   numeric(4, 3),
    sentiment           text,
    outcome             text,                       -- e.g. RESOLVED, CLARIFICATION_ASKED, TICKET_CREATED
    llm_calls           integer NOT NULL DEFAULT 0,
    tool_calls          integer NOT NULL DEFAULT 0,
    input_tokens        integer NOT NULL DEFAULT 0,
    output_tokens       integer NOT NULL DEFAULT 0,
    cost_usd            numeric(10, 6) NOT NULL DEFAULT 0,
    latency_ms          integer,
    first_token_ms      integer,
    trace_id            text,                       -- OpenTelemetry trace; also stored in Langfuse
    error_code          text,
    error_detail        text,
    started_at          timestamptz NOT NULL DEFAULT now(),
    finished_at         timestamptz
);
CREATE INDEX agent_runs_conversation_idx ON agent_runs (conversation_id, started_at);
CREATE INDEX agent_runs_started_idx ON agent_runs (started_at DESC);
CREATE INDEX agent_runs_intent_idx ON agent_runs (intent, started_at DESC);

CREATE TABLE tool_executions (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_run_id     uuid NOT NULL REFERENCES agent_runs (id),
    seq              integer NOT NULL,
    tool_name        text NOT NULL,
    tool_version     text NOT NULL,
    permission_tier  text NOT NULL CHECK (permission_tier IN ('AUTO', 'VALIDATED', 'POLICY', 'HUMAN', 'STAFF')),
    arguments        jsonb NOT NULL,
    status           text NOT NULL CHECK (status IN (
                         'SUCCEEDED', 'FAILED', 'TIMEOUT', 'DENIED', 'NOT_FOUND',
                         'CIRCUIT_OPEN', 'AWAITING_APPROVAL', 'SKIPPED_DUPLICATE')),
    http_status      integer,
    result           jsonb,                         -- masked copy of the response
    error_code       text,
    idempotency_key  text,
    attempts         integer NOT NULL DEFAULT 1,
    latency_ms       integer,
    started_at       timestamptz NOT NULL DEFAULT now(),
    finished_at      timestamptz,
    UNIQUE (agent_run_id, seq)
);
CREATE INDEX tool_executions_tool_idx ON tool_executions (tool_name, started_at DESC);

-- Agent-side view of an approval the business API is holding (e.g. refund PENDING_APPROVAL).
-- The business API is the source of truth; this row is updated from refund/support events
-- so the graph can resume the right thread.
CREATE TABLE approval_requests (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tool_execution_id  uuid NOT NULL REFERENCES tool_executions (id),
    conversation_id    uuid NOT NULL REFERENCES conversations (id),
    business_ref_type  text NOT NULL CHECK (business_ref_type IN ('REFUND', 'CANCELLATION', 'COMPENSATION')),
    business_ref_id    uuid NOT NULL,
    status             text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED')),
    decided_by         uuid,
    decided_at         timestamptz,
    created_at         timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_ref_type, business_ref_id)
);
CREATE INDEX approval_requests_pending_idx ON approval_requests (created_at) WHERE status = 'PENDING';

-- ---------------------------------------------------------------------------
-- Knowledge base
-- ---------------------------------------------------------------------------

CREATE TABLE kb_documents (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title            text NOT NULL,
    source_uri       text NOT NULL,                 -- e.g. knowledge-base/policies/refund-policy.md
    doc_type         text NOT NULL CHECK (doc_type IN ('POLICY', 'SOP', 'GUIDE', 'FAQ')),
    audience         text NOT NULL CHECK (audience IN ('customer', 'staff')),
    version          integer NOT NULL DEFAULT 1,
    checksum         text NOT NULL,                 -- SHA-256 of source; unchanged checksum skips re-index
    status           text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('INDEXING', 'ACTIVE', 'RETIRED', 'FAILED')),
    effective_from   date,
    metadata         jsonb NOT NULL DEFAULT '{}',
    created_at       timestamptz NOT NULL DEFAULT now(),
    indexed_at       timestamptz,
    UNIQUE (source_uri, version)
);

CREATE TABLE kb_chunks (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id      uuid NOT NULL REFERENCES kb_documents (id) ON DELETE CASCADE,
    chunk_index      integer NOT NULL,
    section_path     text NOT NULL,                 -- e.g. 'Refund policy > Cancelled orders'
    content          text NOT NULL,
    token_count      integer NOT NULL,
    audience         text NOT NULL CHECK (audience IN ('customer', 'staff')),  -- denormalized for filtering
    embedding_model  text NOT NULL,
    embedding        vector(1024) NOT NULL,
    content_tsv      tsvector GENERATED ALWAYS AS (to_tsvector('english', section_path || ' ' || content)) STORED,
    metadata         jsonb NOT NULL DEFAULT '{}',
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, chunk_index)
);
CREATE INDEX kb_chunks_embedding_idx ON kb_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX kb_chunks_tsv_idx ON kb_chunks USING gin (content_tsv);
CREATE INDEX kb_chunks_audience_idx ON kb_chunks (audience);

-- ---------------------------------------------------------------------------
-- Quality: feedback and evaluation
-- ---------------------------------------------------------------------------

CREATE TABLE feedback (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id       uuid NOT NULL REFERENCES messages (id),
    conversation_id  uuid NOT NULL REFERENCES conversations (id),
    rating           text NOT NULL CHECK (rating IN ('UP', 'DOWN')),
    reason           text,                          -- e.g. WRONG_INFO, NOT_HELPFUL, RUDE
    comment          text,
    given_by         uuid NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (message_id, given_by)
);

CREATE TABLE evaluation_scores (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_run_id     uuid NOT NULL REFERENCES agent_runs (id),
    eval_run_id      text,                          -- groups scores from one offline eval run
    dataset_case_id  text,                          -- e.g. 'S04-003'
    metric           text NOT NULL,                 -- intent_accuracy, tool_selection, faithfulness, ...
    score            numeric(5, 4) NOT NULL,
    evaluator        text NOT NULL,                 -- 'rule', 'llm_judge:<model>', 'human'
    details          jsonb NOT NULL DEFAULT '{}',
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX evaluation_scores_run_idx ON evaluation_scores (agent_run_id);
CREATE INDEX evaluation_scores_eval_run_idx ON evaluation_scores (eval_run_id, metric);

-- LangGraph checkpoint tables are created by langgraph-checkpoint-postgres
-- (PostgresSaver.setup()) in this same database at orchestrator start-up.
