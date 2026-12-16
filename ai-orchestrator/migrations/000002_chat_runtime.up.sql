-- Week 2 chat runtime: idempotent conversation create, de-duplicable user messages,
-- and one in-flight agent run per conversation enforced by the database (ADR-0009).
-- All three tables are empty in every environment when this runs (no deployment yet), so
-- constraints are added directly and indexes are not built CONCURRENTLY.

ALTER TABLE conversations ADD COLUMN idempotency_key text;  -- from Idempotency-Key on create
CREATE UNIQUE INDEX conversations_owner_idem_key
    ON conversations (owner_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

-- Every customer message carries the client's ID, so a resend can never create a second run.
ALTER TABLE messages ADD CONSTRAINT messages_user_has_client_id
    CHECK (role <> 'USER' OR client_message_id IS NOT NULL);

-- NFR-12: a second concurrent run for the same conversation fails this index -> 409.
CREATE UNIQUE INDEX agent_runs_one_running
    ON agent_runs (conversation_id) WHERE status = 'RUNNING';
