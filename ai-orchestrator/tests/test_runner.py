"""RunManager endings that the integration tests can't force (a database blip mid-run)."""

from uuid import uuid4

import pytest
from helpers import ALICE, ScriptedLLM

from app.auth.dependency import Principal
from app.conversations.repository import StartedRun
from app.graphs.chat import ChatAgent
from app.runs.runner import RunManager

pytestmark = pytest.mark.anyio


class FlakyRepo:
    """Stands in for the repository; finish_run fails the way a pool timeout would."""

    def __init__(self) -> None:
        self.run = StartedRun(run_id=uuid4(), conversation_id=uuid4(), user_message_id=uuid4())
        self.aborted: list[tuple] = []

    async def start_run(self, *args):
        return self.run

    async def recent_messages(self, *args):
        return []

    async def finish_run(self, *args):
        raise TimeoutError("couldn't get a connection from the pool")

    async def abort_run(self, conversation_id, run_id, error_code):
        self.aborted.append((conversation_id, run_id, error_code))
        return True


async def test_finish_run_failure_aborts_the_run_so_the_conversation_is_not_stuck():
    """ADR-0009: without the abort the run stays RUNNING and every message gets 409 for 45 s."""
    repo = FlakyRepo()

    async def spent_today():
        return 0

    agent = ChatAgent(ScriptedLLM(), spent_today, 2, 8.0, 3.0, 3.0)
    runs = RunManager(repo, agent, "fake", history_messages=20, run_timeout=30.0)

    events = [e async for e in await runs.send(Principal(ALICE, frozenset()), uuid4(), "hi", "m1")]

    assert any("RUN_ABORTED" in e for e in events)
    assert repo.aborted == [(repo.run.conversation_id, repo.run.run_id, "INTERNAL")]
