"""SQL for conversations, messages and agent runs (aisupport database).

Run locking follows ADR-0009:
- start and finish lock the conversation row, so seq numbers can't race;
- at most one RUNNING run per conversation (partial unique index, migration 000002);
- a RUNNING run older than the stale limit is taken over (ABORTED + fallback reply) before
  anything else happens, so a crash never leaves a conversation stuck;
- finish only succeeds while the run is still RUNNING (fencing), so a late reply from a
  taken-over run is dropped instead of overwriting newer history.
"""

import base64
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.conversations.schemas import Conversation, ConversationDetail, ConversationPage, Message
from app.errors import (
    ConversationClosed,
    ConversationNotFound,
    IdempotencyKeyReused,
    RunInProgress,
    ValidationFailed,
)
from app.prompts import templates


@dataclass(frozen=True)
class StartedRun:
    run_id: UUID
    conversation_id: UUID
    user_message_id: UUID


@dataclass(frozen=True)
class ReplayedRun:
    """The same clientMessageId was sent again after its run finished: return the stored reply."""

    run_id: UUID
    user_message_id: UUID
    reply_message_id: UUID
    content: str
    intent: str | None
    run_status: str


@dataclass
class RunResult:
    """What finish_run records about a run."""

    status: str  # COMPLETED | FAILED | ABORTED
    reply: str
    intent: str | None = None
    intent_confidence: float | None = None
    outcome: str | None = None
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    latency_ms: int | None = None
    first_token_ms: int | None = None
    prompt_versions: dict[str, int] = field(default_factory=dict)
    error_code: str | None = None


class ConversationRepository:
    def __init__(self, pool: AsyncConnectionPool, stale_after: timedelta) -> None:
        self._pool = pool
        self._stale_after = stale_after

    # --- conversations -------------------------------------------------------------------

    async def create(self, owner_id: UUID, idempotency_key: str) -> tuple[Conversation, bool]:
        """Create a conversation; the same key returns the existing one. Returns (conv, created)."""
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=dict_row)
            await cur.execute(
                """INSERT INTO conversations (owner_type, owner_id, idempotency_key)
                    VALUES ('CUSTOMER', %s, %s)
                    ON CONFLICT (owner_id, idempotency_key) WHERE idempotency_key IS NOT NULL
                    DO NOTHING
                    RETURNING id, status, created_at, updated_at, closed_at""",
                (owner_id, idempotency_key),
            )
            row = await cur.fetchone()
            if row:
                return Conversation.model_validate(row), True
            await cur.execute(
                """SELECT id, status, created_at, updated_at, closed_at FROM conversations
                    WHERE owner_id = %s AND idempotency_key = %s""",
                (owner_id, idempotency_key),
            )
            return Conversation.model_validate(await cur.fetchone()), False

    async def list_owned(
        self, owner_id: UUID, status: str | None, limit: int, cursor: str | None
    ) -> ConversationPage:
        after = _decode_cursor(cursor) if cursor else None
        clauses, params = [sql.SQL("owner_id = %s")], [owner_id]
        if status:
            clauses.append(sql.SQL("status = %s"))
            params.append(status)
        if after:
            clauses.append(sql.SQL("(updated_at, id) < (%s, %s)"))
            params.extend(after)
        params.append(limit + 1)
        query = sql.SQL(
            "SELECT id, status, created_at, updated_at, closed_at FROM conversations WHERE {where}"
            " ORDER BY updated_at DESC, id DESC LIMIT %s"
        ).format(where=sql.SQL(" AND ").join(clauses))
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=dict_row)
            await cur.execute(query, params)
            rows = await cur.fetchall()
        items = [Conversation.model_validate(r) for r in rows[:limit]]
        next_cursor = _encode_cursor(items[-1]) if len(rows) > limit else None
        return ConversationPage(items=items, next_cursor=next_cursor)

    async def get(self, owner_id: UUID, conversation_id: UUID) -> ConversationDetail:
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=dict_row)
            await cur.execute(
                "SELECT id, status, created_at, updated_at, closed_at FROM conversations"
                " WHERE id = %s AND owner_id = %s",
                (conversation_id, owner_id),
            )
            conv = await cur.fetchone()
            if conv is None:
                raise ConversationNotFound()
            await cur.execute(
                """SELECT id, seq, role, content, citations, created_at FROM (
                       SELECT * FROM messages WHERE conversation_id = %s
                       ORDER BY seq DESC LIMIT 100) last
                   ORDER BY seq""",
                (conversation_id,),
            )
            messages = [Message.model_validate(r) for r in await cur.fetchall()]
        return ConversationDetail(**conv, messages=messages)

    async def close(self, owner_id: UUID, conversation_id: UUID) -> Conversation:
        """Idempotent by state: closing a closed conversation returns it unchanged (ADR-0009)."""
        async with self._pool.connection() as conn, conn.transaction():
            await self._lock_owned(conn, owner_id, conversation_id)
            await self._take_over_stale(conn, conversation_id)
            if await self._has_running_run(conn, conversation_id):
                raise RunInProgress()
            cur = conn.cursor(row_factory=dict_row)
            await cur.execute(
                """UPDATE conversations
                    SET status = 'CLOSED', closed_at = coalesce(closed_at, now()),
                        updated_at = CASE WHEN status = 'CLOSED' THEN updated_at ELSE now() END
                    WHERE id = %s RETURNING id, status, created_at, updated_at, closed_at""",
                (conversation_id,),
            )
            return Conversation.model_validate(await cur.fetchone())

    # --- runs ----------------------------------------------------------------------------

    async def start_run(
        self,
        owner_id: UUID,
        conversation_id: UUID,
        content: str,
        client_message_id: str,
        graph_name: str,
        graph_version: str,
        model: str,
    ) -> StartedRun | ReplayedRun:
        """Persist the user message and a RUNNING run in one transaction, before any LLM call."""
        try:
            async with self._pool.connection() as conn, conn.transaction():
                status = await self._lock_owned(conn, owner_id, conversation_id)
                if status == "CLOSED":
                    raise ConversationClosed()
                await self._take_over_stale(conn, conversation_id)

                replay = await self._existing_message(
                    conn, conversation_id, client_message_id, content
                )
                if replay is not None:
                    return replay
                if await self._has_running_run(conn, conversation_id):
                    raise RunInProgress()

                run_id = uuid4()
                await conn.execute(
                    """INSERT INTO agent_runs
                           (id, conversation_id, graph_name, graph_version, model, status)
                       VALUES (%s, %s, %s, %s, %s, 'RUNNING')""",
                    (run_id, conversation_id, graph_name, graph_version, model),
                )
                message_id = await self._insert_message(
                    conn,
                    conversation_id,
                    "USER",
                    content,
                    run_id,
                    author_id=owner_id,
                    client_message_id=client_message_id,
                )
                await conn.execute(
                    "UPDATE agent_runs SET trigger_message_id = %s WHERE id = %s",
                    (message_id, run_id),
                )
                return StartedRun(run_id, conversation_id, message_id)
        except psycopg.errors.UniqueViolation as exc:
            # The row lock makes these unreachable in practice; the constraints are the backstop.
            constraint = exc.diag.constraint_name
            if constraint == "agent_runs_one_running":
                raise RunInProgress() from exc
            if constraint == "messages_conversation_id_client_message_id_key":
                raise RunInProgress() from exc
            raise

    async def finish_run(
        self, conversation_id: UUID, run_id: UUID, result: RunResult
    ) -> UUID | None:
        """Record the run and its reply. Returns the reply message id, or None when the run was
        taken over meanwhile (fencing): its reply is then discarded."""
        async with self._pool.connection() as conn, conn.transaction():
            await conn.execute(
                "SELECT 1 FROM conversations WHERE id = %s FOR UPDATE", (conversation_id,)
            )
            cur = await conn.execute(
                """UPDATE agent_runs SET
                       status = %s, intent = %s, intent_confidence = %s, outcome = %s,
                       llm_calls = %s, input_tokens = %s, output_tokens = %s, cost_usd = %s,
                       latency_ms = %s, first_token_ms = %s, prompt_versions = %s,
                       error_code = %s, finished_at = now()
                   WHERE id = %s AND status = 'RUNNING'
                   RETURNING id""",
                (
                    result.status,
                    result.intent,
                    result.intent_confidence,
                    result.outcome,
                    result.llm_calls,
                    result.input_tokens,
                    result.output_tokens,
                    result.cost_usd,
                    result.latency_ms,
                    result.first_token_ms,
                    Jsonb(result.prompt_versions),
                    result.error_code,
                    run_id,
                ),
            )
            if await cur.fetchone() is None:
                return None
            metadata = {"intent": result.intent, "outcome": result.outcome}
            return await self._insert_message(
                conn, conversation_id, "ASSISTANT", result.reply, run_id, metadata=metadata
            )

    async def recent_messages(
        self, conversation_id: UUID, before_seq_of: UUID, limit: int
    ) -> list[dict[str, str]]:
        """Up to `limit` messages before the given user message, oldest first."""
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=dict_row)
            await cur.execute(
                """SELECT role, content FROM (
                       SELECT role, content, seq FROM messages
                       WHERE conversation_id = %s
                         AND seq < (SELECT seq FROM messages WHERE id = %s)
                         AND role IN ('USER', 'ASSISTANT')
                       ORDER BY seq DESC LIMIT %s) last
                   ORDER BY seq""",
                (conversation_id, before_seq_of, limit),
            )
            return list(await cur.fetchall())

    async def spent_today_usd(self) -> Decimal:
        """LLM spend since 00:00 UTC across all runs (NFR-18 daily budget)."""
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """SELECT coalesce(sum(cost_usd), 0) FROM agent_runs
                   WHERE started_at >=
                         date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'"""
            )
            row = await cur.fetchone()
            return Decimal(row[0])

    async def sweep_stale(self) -> int:
        """Take over every stale RUNNING run (service startup). Returns how many."""
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                "SELECT DISTINCT conversation_id FROM agent_runs"
                " WHERE status = 'RUNNING' AND started_at < now() - %s",
                (self._stale_after,),
            )
            conversation_ids = [r[0] for r in await cur.fetchall()]
        taken = 0
        for conversation_id in conversation_ids:
            async with self._pool.connection() as conn, conn.transaction():
                await conn.execute(
                    "SELECT 1 FROM conversations WHERE id = %s FOR UPDATE", (conversation_id,)
                )
                taken += await self._take_over_stale(conn, conversation_id)
        return taken

    async def abort_run(self, conversation_id: UUID, run_id: UUID, error_code: str) -> bool:
        """Abort one RUNNING run now (shutdown or run timeout) and write the fallback reply."""
        async with self._pool.connection() as conn, conn.transaction():
            await conn.execute(
                "SELECT 1 FROM conversations WHERE id = %s FOR UPDATE", (conversation_id,)
            )
            return await self._abort(conn, conversation_id, run_id, error_code)

    # --- helpers -------------------------------------------------------------------------

    async def _lock_owned(
        self, conn: psycopg.AsyncConnection, owner_id: UUID, conversation_id: UUID
    ) -> str:
        cur = await conn.execute(
            "SELECT status FROM conversations WHERE id = %s AND owner_id = %s FOR UPDATE",
            (conversation_id, owner_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise ConversationNotFound()  # missing and not-owned look the same (rule 4)
        return row[0]

    async def _has_running_run(self, conn: psycopg.AsyncConnection, conversation_id: UUID) -> bool:
        cur = await conn.execute(
            "SELECT 1 FROM agent_runs WHERE conversation_id = %s AND status = 'RUNNING'",
            (conversation_id,),
        )
        return await cur.fetchone() is not None

    async def _take_over_stale(self, conn: psycopg.AsyncConnection, conversation_id: UUID) -> int:
        cur = await conn.execute(
            """SELECT id FROM agent_runs
               WHERE conversation_id = %s AND status = 'RUNNING' AND started_at < now() - %s""",
            (conversation_id, self._stale_after),
        )
        stale = [r[0] for r in await cur.fetchall()]
        for run_id in stale:
            await self._abort(conn, conversation_id, run_id, "STALE")
        return len(stale)

    async def _abort(
        self, conn: psycopg.AsyncConnection, conversation_id: UUID, run_id: UUID, error_code: str
    ) -> bool:
        cur = await conn.execute(
            """UPDATE agent_runs
               SET status = 'ABORTED', error_code = %s, outcome = 'ABORTED', finished_at = now()
               WHERE id = %s AND status = 'RUNNING' RETURNING id""",
            (error_code, run_id),
        )
        if await cur.fetchone() is None:
            return False
        await self._insert_message(
            conn,
            conversation_id,
            "ASSISTANT",
            templates.RUN_ABORTED,
            run_id,
            metadata={"intent": None, "outcome": "ABORTED"},
        )
        return True

    async def _existing_message(
        self,
        conn: psycopg.AsyncConnection,
        conversation_id: UUID,
        client_message_id: str,
        content: str,
    ) -> ReplayedRun | None:
        cur = conn.cursor(row_factory=dict_row)
        await cur.execute(
            """SELECT m.id, m.content, m.agent_run_id, r.status
               FROM messages m LEFT JOIN agent_runs r ON r.id = m.agent_run_id
               WHERE m.conversation_id = %s AND m.client_message_id = %s""",
            (conversation_id, client_message_id),
        )
        row = await cur.fetchone()
        if row is None:
            return None
        if row["content"] != content:
            raise IdempotencyKeyReused()
        if row["status"] == "RUNNING":
            raise RunInProgress()
        await cur.execute(
            """SELECT id, content, metadata FROM messages
               WHERE agent_run_id = %s AND role = 'ASSISTANT' ORDER BY seq LIMIT 1""",
            (row["agent_run_id"],),
        )
        reply = await cur.fetchone()
        if reply is None:  # a finished run always has a reply; treat a gap as a bad request
            raise ValidationFailed("The original message has no stored reply")
        return ReplayedRun(
            run_id=row["agent_run_id"],
            user_message_id=row["id"],
            reply_message_id=reply["id"],
            content=reply["content"],
            intent=(reply["metadata"] or {}).get("intent"),
            run_status=row["status"],
        )

    async def _insert_message(
        self,
        conn: psycopg.AsyncConnection,
        conversation_id: UUID,
        role: str,
        content: str,
        run_id: UUID,
        *,
        author_id: UUID | None = None,
        client_message_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> UUID:
        # The caller holds the conversation row lock, so MAX(seq) + 1 can't race.
        cur = await conn.execute(
            """INSERT INTO messages
                   (conversation_id, seq, role, author_id, content, client_message_id,
                                     agent_run_id, metadata)
               VALUES (%s,
                       (SELECT coalesce(max(seq), 0) + 1 FROM messages
                        WHERE conversation_id = %s),
                       %s, %s, %s, %s, %s, %s)
               RETURNING id""",
            (
                conversation_id,
                conversation_id,
                role,
                author_id,
                content,
                client_message_id,
                run_id,
                Jsonb(metadata or {}),
            ),
        )
        message_id = (await cur.fetchone())[0]
        await conn.execute(
            "UPDATE conversations SET updated_at = now() WHERE id = %s", (conversation_id,)
        )
        return message_id


def _encode_cursor(conv: Conversation) -> str:
    raw = json.dumps([conv.updated_at.isoformat(), str(conv.id)])
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        updated_at, conv_id = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return datetime.fromisoformat(updated_at), UUID(conv_id)
    except (ValueError, TypeError) as exc:
        raise ValidationFailed("Invalid cursor") from exc
