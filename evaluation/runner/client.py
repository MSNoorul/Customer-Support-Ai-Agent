"""Talks to the running stack exactly as a customer app would: login, conversation, SSE."""

import time
import uuid
from dataclasses import dataclass, field

import httpx2

from runner.identities import Identity

SEND_TIMEOUT = httpx2.Timeout(10.0, read=45.0)


@dataclass
class Observation:
    """What one run of a case produced, as seen from outside the stack."""

    reply: str | None = None
    intent: str | None = None
    escalated: bool = False
    ticket_number: str | None = None
    tools: list[str] = field(default_factory=list)
    run_id: str | None = None
    error_code: str | None = None
    latency_ms: int = 0


class StackClient:
    def __init__(
        self,
        business_url: str,
        orchestrator_url: str,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        self._business = httpx2.Client(base_url=business_url, timeout=10.0, transport=transport)
        self._orchestrator = httpx2.Client(
            base_url=orchestrator_url, timeout=SEND_TIMEOUT, transport=transport
        )
        self._tokens: dict[str, str] = {}

    def close(self) -> None:
        self._business.close()
        self._orchestrator.close()

    def token(self, identity: Identity, refresh: bool = False) -> str:
        """One login per identity per eval run (logins are argon2-hashed and memory-hungry)."""
        if refresh or identity.name not in self._tokens:
            resp = self._business.post(
                "/api/v1/auth/login",
                json={"email": identity.email, "password": identity.password.get_secret_value()},
            )
            resp.raise_for_status()
            self._tokens[identity.name] = resp.json()["accessToken"]
        return self._tokens[identity.name]

    def run_message(self, identity: Identity, content: str) -> Observation:
        """Send one message in a fresh conversation and collect what came back."""
        started = time.monotonic()
        obs = self._run_message(identity, content, refresh=False)
        if obs.error_code == "UNAUTHENTICATED":
            obs = self._run_message(identity, content, refresh=True)
        obs.latency_ms = int((time.monotonic() - started) * 1000)
        return obs

    def _run_message(self, identity: Identity, content: str, refresh: bool) -> Observation:
        headers = {"Authorization": f"Bearer {self.token(identity, refresh=refresh)}"}

        created = self._orchestrator.post(
            "/v1/conversations", headers={**headers, "Idempotency-Key": uuid.uuid4().hex}, json={}
        )
        if created.status_code not in (200, 201):
            return Observation(error_code=_problem_code(created))
        conversation_id = created.json()["id"]

        body = {"content": content, "clientMessageId": uuid.uuid4().hex}
        url = f"/v1/conversations/{conversation_id}/messages"
        with self._orchestrator.stream("POST", url, headers=headers, json=body) as resp:
            if resp.status_code != 200:
                resp.read()
                return Observation(error_code=_problem_code(resp))
            return _collect(httpx2.EventSource(resp))


def _collect(events: httpx2.EventSource) -> Observation:
    obs = Observation()
    for sse in events:
        data = sse.json() if sse.data else {}
        match sse.event:
            case "run.started":
                obs.run_id = data.get("runId")
            case "tool.started":
                obs.tools.append(data["tool"])
            case "run.escalated":
                obs.escalated = True
                obs.ticket_number = data.get("ticketNumber")
            case "error":
                obs.error_code = data.get("code")
            case "message.completed":
                obs.reply = data.get("content")
                obs.intent = data.get("intent")
                obs.escalated = obs.escalated or bool(data.get("escalated"))
                break
    return obs


def _problem_code(resp: httpx2.Response) -> str:
    try:
        return resp.json()["code"]
    except (ValueError, KeyError, TypeError):
        return f"HTTP_{resp.status_code}"
