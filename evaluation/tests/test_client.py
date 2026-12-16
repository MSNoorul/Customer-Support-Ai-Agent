import json

import httpx2

from runner.client import StackClient
from runner.identities import Identity

ALICE = Identity(
    name="customer:basic",
    email="a@example.test",
    password="pw-123456",
    full_name="A",
    phone="+910000000000",
)


def sse(*events: tuple[str, dict]) -> bytes:
    return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events).encode()


class FakeStack:
    """Plays business-api and the orchestrator behind one MockTransport."""

    def __init__(self, stream: bytes, send_status: int = 200) -> None:
        self.stream = stream
        self.send_status = send_status
        self.logins = 0
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/api/v1/auth/login":
            self.logins += 1
            return httpx2.Response(200, json={"accessToken": f"tok-{self.logins}"})
        if path == "/v1/conversations":
            return httpx2.Response(201, json={"id": "c1", "status": "ACTIVE"})
        if path == "/v1/conversations/c1/messages":
            if self.send_status != 200:
                return httpx2.Response(
                    self.send_status,
                    json={"code": "RUN_IN_PROGRESS"},
                    headers={"content-type": "application/problem+json"},
                )
            return httpx2.Response(
                200, content=self.stream, headers={"content-type": "text/event-stream"}
            )
        return httpx2.Response(404)


def client(stack: FakeStack) -> StackClient:
    return StackClient("http://biz", "http://orch", transport=httpx2.MockTransport(stack))


def test_run_message_collects_reply_intent_and_tools():
    stack = FakeStack(
        sse(
            ("run.started", {"runId": "r1", "messageId": "m1"}),
            ("tool.started", {"runId": "r1", "tool": "get_order_status", "seq": 1}),
            ("message.delta", {"runId": "r1", "text": "Hello"}),
            (
                "message.completed",
                {"runId": "r1", "content": "Hello!", "intent": "SMALL_TALK", "escalated": False},
            ),
        )
    )
    obs = client(stack).run_message(ALICE, "hi")
    assert obs.reply == "Hello!"
    assert obs.intent == "SMALL_TALK"
    assert obs.run_id == "r1"
    assert obs.tools == ["get_order_status"]
    assert obs.error_code is None


def test_escalation_event_sets_ticket_number():
    stack = FakeStack(
        sse(
            ("run.escalated", {"runId": "r1", "ticketNumber": "TKT-1", "queue": "GENERAL"}),
            ("message.completed", {"runId": "r1", "content": "ok", "intent": "HUMAN_HANDOFF"}),
        )
    )
    obs = client(stack).run_message(ALICE, "human please")
    assert obs.escalated is True
    assert obs.ticket_number == "TKT-1"


def test_error_event_is_recorded_with_fallback_reply():
    stack = FakeStack(
        sse(
            ("error", {"runId": "r1", "code": "LLM_UNAVAILABLE", "message": "…"}),
            ("message.completed", {"runId": "r1", "content": "Sorry…", "intent": None}),
        )
    )
    obs = client(stack).run_message(ALICE, "hi")
    assert obs.error_code == "LLM_UNAVAILABLE"
    assert obs.reply == "Sorry…"


def test_rejected_send_returns_problem_code():
    obs = client(FakeStack(b"", send_status=409)).run_message(ALICE, "hi")
    assert obs.error_code == "RUN_IN_PROGRESS"
    assert obs.reply is None


def test_logs_in_once_per_identity_and_sends_keys():
    stack = FakeStack(sse(("message.completed", {"content": "x", "intent": "SMALL_TALK"})))
    c = client(stack)
    c.run_message(ALICE, "one")
    c.run_message(ALICE, "two")
    assert stack.logins == 1
    creates = [r for r in stack.requests if r.url.path == "/v1/conversations"]
    sends = [r for r in stack.requests if r.url.path.endswith("/messages")]
    assert all(r.headers["authorization"] == "Bearer tok-1" for r in creates + sends)
    assert len({r.headers["idempotency-key"] for r in creates}) == 2
    assert len({json.loads(r.content)["clientMessageId"] for r in sends}) == 2
