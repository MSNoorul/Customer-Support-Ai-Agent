"""Repository behaviour against real Postgres: FR-02, FR-03, FR-04, NFR-10, NFR-12, ADR-0009."""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from app.conversations.repository import ConversationRepository, ReplayedRun, RunResult, StartedRun
from app.errors import (
    ConversationClosed,
    ConversationNotFound,
    IdempotencyKeyReused,
    RunInProgress,
)
from app.prompts import templates

pytestmark = pytest.mark.anyio

ALICE = UUID("6f1c2b9e-4d4a-4a3e-9c1e-1f2a3b4c5d6e")
BOB = UUID("0b0b0b0b-0000-4000-8000-000000000000")


async def start(repo, conv_id, content="hi there", client_id=None, owner=ALICE):
    return await repo.start_run(
        owner, conv_id, content, client_id or uuid4().hex, "chat", "test", "fake-model"
    )


def done(reply="Hello!"):
    return RunResult(status="COMPLETED", reply=reply, intent="SMALL_TALK", intent_confidence=0.95)


async def new_conversation(repo, owner=ALICE):
    conv, _ = await repo.create(owner, uuid4().hex)
    return conv.id


async def make_stale(pool, run_id):
    async with pool.connection() as conn:
        await conn.execute(
            "UPDATE agent_runs SET started_at = now() - interval '60 seconds' WHERE id = %s",
            (run_id,),
        )


async def test_create_conversation_same_key_twice_returns_same_id(repo):
    first, created = await repo.create(ALICE, "key-12345678")
    again, created_again = await repo.create(ALICE, "key-12345678")
    other, _ = await repo.create(BOB, "key-12345678")  # keys are per owner
    assert created and not created_again
    assert first.id == again.id != other.id


async def test_get_other_customers_conversation_returns_404(repo):
    conv_id = await new_conversation(repo, owner=ALICE)
    with pytest.raises(ConversationNotFound):
        await repo.get(BOB, conv_id)
    with pytest.raises(ConversationNotFound):
        await start(repo, conv_id, owner=BOB)
    with pytest.raises(ConversationNotFound):
        await repo.close(BOB, conv_id)


async def test_list_returns_only_own_conversations_with_paging(repo):
    mine = [await new_conversation(repo) for _ in range(3)]
    await new_conversation(repo, owner=BOB)

    page1 = await repo.list_owned(ALICE, None, 2, None)
    page2 = await repo.list_owned(ALICE, None, 2, page1.next_cursor)
    ids = [c.id for c in page1.items + page2.items]
    assert sorted(ids) == sorted(mine)
    assert page2.next_cursor is None


async def test_user_message_and_reply_get_increasing_seq(repo):
    conv_id = await new_conversation(repo)
    run = await start(repo, conv_id)
    assert isinstance(run, StartedRun)
    await repo.finish_run(conv_id, run.run_id, done())
    run2 = await start(repo, conv_id, "and another")
    await repo.finish_run(conv_id, run2.run_id, done("Sure."))

    detail = await repo.get(ALICE, conv_id)
    assert [(m.seq, m.role) for m in detail.messages] == [
        (1, "USER"),
        (2, "ASSISTANT"),
        (3, "USER"),
        (4, "ASSISTANT"),
    ]


async def test_history_survives_restart(repo, pool):
    conv_id = await new_conversation(repo)
    run = await start(repo, conv_id, "remember me")
    await repo.finish_run(conv_id, run.run_id, done())

    fresh = ConversationRepository(pool, stale_after=timedelta(seconds=45))  # new service instance
    detail = await fresh.get(ALICE, conv_id)
    assert [m.content for m in detail.messages] == ["remember me", "Hello!"]


async def test_second_message_while_running_returns_409(repo):
    conv_id = await new_conversation(repo)
    await start(repo, conv_id)
    with pytest.raises(RunInProgress):
        await start(repo, conv_id, "again")


async def test_concurrent_sends_start_exactly_one_run(repo):
    conv_id = await new_conversation(repo)
    results = await asyncio.gather(
        *(start(repo, conv_id, f"msg {i}") for i in range(5)), return_exceptions=True
    )
    started = [r for r in results if isinstance(r, StartedRun)]
    assert len(started) == 1
    assert all(isinstance(r, RunInProgress) for r in results if not isinstance(r, StartedRun))


async def test_same_client_message_id_twice_replays_same_reply(repo):
    conv_id = await new_conversation(repo)
    first = await start(repo, conv_id, "hello", client_id="client-0001")
    reply_id = await repo.finish_run(conv_id, first.run_id, done("Hi! How can I help?"))

    again = await start(repo, conv_id, "hello", client_id="client-0001")
    assert isinstance(again, ReplayedRun)
    assert again.run_id == first.run_id
    assert again.reply_message_id == reply_id
    assert again.content == "Hi! How can I help?"
    assert len((await repo.get(ALICE, conv_id)).messages) == 2  # nothing new written


async def test_same_client_message_id_while_running_returns_409(repo):
    conv_id = await new_conversation(repo)
    await start(repo, conv_id, "hello", client_id="client-0001")
    with pytest.raises(RunInProgress):
        await start(repo, conv_id, "hello", client_id="client-0001")


async def test_same_client_message_id_new_content_returns_422(repo):
    conv_id = await new_conversation(repo)
    run = await start(repo, conv_id, "hello", client_id="client-0001")
    await repo.finish_run(conv_id, run.run_id, done())
    with pytest.raises(IdempotencyKeyReused):
        await start(repo, conv_id, "something else", client_id="client-0001")


async def test_message_after_close_returns_409(repo):
    conv_id = await new_conversation(repo)
    await repo.close(ALICE, conv_id)
    with pytest.raises(ConversationClosed):
        await start(repo, conv_id)


async def test_close_twice_returns_same_state(repo):
    conv_id = await new_conversation(repo)
    first = await repo.close(ALICE, conv_id)
    second = await repo.close(ALICE, conv_id)
    assert first.status == second.status == "CLOSED"
    assert first.closed_at == second.closed_at


async def test_close_while_running_returns_409(repo):
    conv_id = await new_conversation(repo)
    await start(repo, conv_id)
    with pytest.raises(RunInProgress):
        await repo.close(ALICE, conv_id)


async def test_retry_after_crash_takes_over_and_replays_fallback(repo, pool):
    conv_id = await new_conversation(repo)
    crashed = await start(repo, conv_id, "hello", client_id="client-0001")
    await make_stale(pool, crashed.run_id)  # the process died 60 s ago

    retry = await start(repo, conv_id, "hello", client_id="client-0001")
    assert isinstance(retry, ReplayedRun)
    assert retry.run_status == "ABORTED"
    assert retry.content == templates.RUN_ABORTED


async def test_close_after_crashed_run_succeeds(repo, pool):
    conv_id = await new_conversation(repo)
    crashed = await start(repo, conv_id)
    await make_stale(pool, crashed.run_id)
    assert (await repo.close(ALICE, conv_id)).status == "CLOSED"


async def test_finish_after_takeover_writes_nothing(repo, pool):
    conv_id = await new_conversation(repo)
    slow = await start(repo, conv_id, "slow one")
    await make_stale(pool, slow.run_id)
    newer = await start(repo, conv_id, "newer one")  # takes over the slow run
    assert isinstance(newer, StartedRun)

    assert await repo.finish_run(conv_id, slow.run_id, done("late reply")) is None
    contents = [m.content for m in (await repo.get(ALICE, conv_id)).messages]
    assert "late reply" not in contents
    assert contents == ["slow one", templates.RUN_ABORTED, "newer one"]


async def test_startup_sweep_takes_over_stale_runs(repo, pool):
    conv_id = await new_conversation(repo)
    run = await start(repo, conv_id)
    await make_stale(pool, run.run_id)
    assert await repo.sweep_stale() == 1
    assert (await repo.get(ALICE, conv_id)).messages[-1].content == templates.RUN_ABORTED


async def test_recent_messages_returns_history_before_current_message(repo):
    conv_id = await new_conversation(repo)
    first = await start(repo, conv_id, "my order is late")
    await repo.finish_run(conv_id, first.run_id, done("Sorry to hear that."))
    second = await start(repo, conv_id, "any update?")

    history = await repo.recent_messages(conv_id, second.user_message_id, limit=20)
    assert history == [
        {"role": "USER", "content": "my order is late"},
        {"role": "ASSISTANT", "content": "Sorry to hear that."},
    ]


async def test_spent_today_sums_run_costs(repo):
    conv_id = await new_conversation(repo)
    run = await start(repo, conv_id)
    result = done()
    result.cost_usd = __import__("decimal").Decimal("0.0072")
    await repo.finish_run(conv_id, run.run_id, result)
    assert await repo.spent_today_usd() == __import__("decimal").Decimal("0.0072")
