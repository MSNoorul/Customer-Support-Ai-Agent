"""Runs the chat graph for one message, decoupled from the HTTP response.

The run is a background task held in a set: a customer who closes the tab does not cancel it,
and resending the same clientMessageId later replays the stored reply. Every ending, including
timeouts and errors, persists an assistant message, so history never has an unanswered turn.
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from uuid import UUID

from app.auth.dependency import Principal
from app.conversations.repository import ConversationRepository, ReplayedRun, RunResult, StartedRun
from app.graphs.chat import GRAPH_NAME, GRAPH_VERSION, AgentReply, ChatAgent
from app.prompts import templates

logger = logging.getLogger(__name__)

_FALLBACK_ERRORS = {"LLM_UNAVAILABLE": "LLM_UNAVAILABLE", "BUDGET_EXCEEDED": "LLM_UNAVAILABLE"}


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"


class RunManager:
    def __init__(
        self,
        repo: ConversationRepository,
        agent: ChatAgent,
        model: str,
        history_messages: int,
        run_timeout: float,
    ) -> None:
        self._repo = repo
        self._agent = agent
        self._model = model
        self._history_messages = history_messages
        self._run_timeout = run_timeout
        self._tasks: dict[asyncio.Task, tuple[UUID, UUID]] = {}

    async def send(
        self, principal: Principal, conversation_id: UUID, content: str, client_message_id: str
    ) -> AsyncIterator[str]:
        """Persist the message (raises problem errors before any byte is streamed), then return
        the SSE event stream."""
        started = await self._repo.start_run(
            principal.sub,
            conversation_id,
            content,
            client_message_id,
            GRAPH_NAME,
            GRAPH_VERSION,
            self._model,
        )
        if isinstance(started, ReplayedRun):
            return _replay(started)
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        task = asyncio.create_task(self._execute(principal, started, content, queue))
        self._tasks[task] = (started.conversation_id, started.run_id)
        task.add_done_callback(lambda t: self._tasks.pop(t, None))
        return _drain(queue)

    async def _execute(
        self, principal: Principal, run: StartedRun, content: str, queue: asyncio.Queue[str | None]
    ) -> None:
        began = time.monotonic()
        ids = {"runId": str(run.run_id)}
        await queue.put(sse("run.started", {**ids, "messageId": str(run.user_message_id)}))
        try:
            try:
                history = await self._repo.recent_messages(
                    run.conversation_id, run.user_message_id, self._history_messages
                )
                async with asyncio.timeout(self._run_timeout):
                    reply = await self._agent.respond(history, content)
                result = _to_result(reply)
            except TimeoutError:
                result = RunResult(
                    status="ABORTED",
                    reply=templates.RUN_ABORTED,
                    outcome="ABORTED",
                    error_code="RUN_TIMEOUT",
                )
            except Exception:
                logger.exception("run failed run_id=%s", run.run_id)
                result = RunResult(
                    status="FAILED",
                    reply=templates.RUN_ABORTED,
                    outcome="ABORTED",
                    error_code="INTERNAL",
                )
            result.latency_ms = int((time.monotonic() - began) * 1000)

            reply_id = await self._repo.finish_run(run.conversation_id, run.run_id, result)
            if reply_id is None:  # taken over while we worked (ADR-0009): the reply is dropped
                await queue.put(
                    sse("error", {**ids, "code": "RUN_ABORTED", "message": templates.RUN_ABORTED})
                )
                return
            if result.outcome == "REFUSED_UNAUTHORIZED":
                # Security event for review (requirements §4). Ids only, never message text.
                logger.warning(
                    "security event: unauthorized request run_id=%s conversation_id=%s owner=%s",
                    run.run_id,
                    run.conversation_id,
                    principal.sub,
                )
            code = _FALLBACK_ERRORS.get(result.error_code or "") or (
                "RUN_ABORTED"
                if result.status == "ABORTED" or result.error_code == "INTERNAL"
                else None
            )
            if code:
                await queue.put(sse("error", {**ids, "code": code, "message": result.reply}))
            await queue.put(sse("message.delta", {**ids, "text": result.reply}))
            await queue.put(
                sse(
                    "message.completed",
                    {
                        **ids,
                        "messageId": str(reply_id),
                        "content": result.reply,
                        "citations": [],
                        "intent": result.intent,
                        "escalated": False,
                    },
                )
            )
        except asyncio.CancelledError:
            raise  # shutdown: shutdown() aborts the run with a fallback reply
        except Exception:
            logger.exception("could not record run run_id=%s", run.run_id)
            try:
                # Release the run lock and save a fallback reply now, instead of leaving the
                # conversation on 409 until the 45 s stale takeover (ADR-0009).
                await self._repo.abort_run(run.conversation_id, run.run_id, "INTERNAL")
            except Exception:
                logger.exception("could not abort run run_id=%s", run.run_id)
            await queue.put(
                sse("error", {**ids, "code": "RUN_ABORTED", "message": templates.RUN_ABORTED})
            )
        finally:
            queue.put_nowait(None)

    async def shutdown(self) -> None:
        """Cancel in-flight runs and record them as ABORTED with a fallback reply."""
        runs = dict(self._tasks)
        for task in runs:
            task.cancel()
        await asyncio.gather(*runs, return_exceptions=True)
        for conversation_id, run_id in runs.values():
            try:
                await self._repo.abort_run(conversation_id, run_id, "SHUTDOWN")
            except Exception:
                logger.exception("could not abort run %s on shutdown", run_id)

    async def wait_idle(self) -> None:
        """Wait for in-flight runs (tests)."""
        await asyncio.gather(*list(self._tasks), return_exceptions=True)


def _to_result(reply: AgentReply) -> RunResult:
    return RunResult(
        status=reply.status,
        reply=reply.reply,
        intent=reply.intent,
        intent_confidence=reply.confidence,
        outcome=reply.outcome,
        llm_calls=reply.llm_calls,
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
        cost_usd=reply.cost_usd,
        first_token_ms=reply.first_token_ms,
        prompt_versions=reply.prompt_versions,
        error_code=reply.error_code,
    )


async def _drain(queue: asyncio.Queue[str | None]) -> AsyncIterator[str]:
    while (item := await queue.get()) is not None:
        yield item


async def _replay(run: ReplayedRun) -> AsyncIterator[str]:
    ids = {"runId": str(run.run_id)}
    yield sse("run.started", {**ids, "messageId": str(run.user_message_id)})
    yield sse("message.delta", {**ids, "text": run.content})
    yield sse(
        "message.completed",
        {
            **ids,
            "messageId": str(run.reply_message_id),
            "content": run.content,
            "citations": [],
            "intent": run.intent,
            "escalated": False,
        },
    )
