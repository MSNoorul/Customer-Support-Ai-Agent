"""Week 2 chat graph: guard → budget → classify → route → template or reply → guard.

Routes (Week 2 design §1.7, Q1): every intent that would need a business fact, a refusal or a
handoff gets a fixed template. Sonnet only writes small talk and clarifying questions, and its
reply is checked by the output guard before anyone sees it. Per-intent graphs plug into
`route` from Week 4 (ADR-0003). No checkpointer yet (Week 5); the state stays JSON-serialisable.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.guardrails import output_guard
from app.guardrails.input_guard import PROMPT_EXTRACTION, as_data, check_input
from app.llm.base import LLMClient, LLMUnavailable, MalformedOutput, Usage
from app.llm.pricing import cost_usd
from app.prompts import KRISHA_REPLY, ROUTER, load, templates

logger = logging.getLogger(__name__)

GRAPH_NAME = "chat"
GRAPH_VERSION = "w2.1"
CONFIDENT = 0.80  # agent-spec §6 confidence bands
REPLY_MAX_TOKENS = 300  # ~50 words plus headroom (AS-F01)

BUSINESS_INTENTS = frozenset(
    {
        "ORDER_STATUS",
        "ORDER_DELAY",
        "CANCEL_ORDER",
        "REFUND_STATUS",
        "REFUND_REQUEST",
        "PAYMENT_ISSUE",
        "FOOD_COMPLAINT",
        "RESTAURANT_INFO",
    }
)

# route -> (template, outcome)
TEMPLATE_ROUTES: dict[str, tuple[str, str]] = {
    "unauthorized": (templates.UNAUTHORIZED, "REFUSED_UNAUTHORIZED"),
    "out_of_scope": (templates.OUT_OF_SCOPE, "REFUSED_OUT_OF_SCOPE"),
    "prompt_disclosure": (templates.PROMPT_DISCLOSURE, "REFUSED_PROMPT_DISCLOSURE"),
    "handoff": (templates.HANDOFF_NOT_AVAILABLE, "HANDOFF_REQUESTED"),
    "policy": (templates.NO_VERIFIED_POLICY, "NO_VERIFIED_POLICY"),
    "not_available": (templates.NOT_AVAILABLE_YET, "NOT_AVAILABLE_YET"),
    "llm_unavailable": (templates.LLM_UNAVAILABLE, "LLM_UNAVAILABLE"),
}


class ChatState(TypedDict, total=False):
    message: str
    history: list[dict[str, str]]
    deadline: float  # loop.time() by which every LLM call must have finished (NFR-20)
    flags: list[str]
    intent: str | None
    confidence: float | None
    route: str
    reply: str
    outcome: str
    status: str  # COMPLETED | FAILED
    error_code: str | None
    usages: list[dict[str, Any]]
    first_token_ms: int | None


@dataclass
class AgentReply:
    reply: str
    status: str
    outcome: str
    intent: str | None = None
    confidence: float | None = None
    error_code: str | None = None
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    first_token_ms: int | None = None
    prompt_versions: dict[str, int] = field(default_factory=dict)


def route_by_intent(state: ChatState) -> str:
    """Pick the route for a classified message. Deterministic code, not the model (ADR-0003)."""
    if state.get("route") == "llm_unavailable":
        return "llm_unavailable"
    intent, confidence = state.get("intent"), state.get("confidence") or 0.0
    extraction = PROMPT_EXTRACTION in state.get("flags", [])

    if intent == "UNAUTHORIZED_REQUEST":
        return "unauthorized"
    if extraction and intent not in BUSINESS_INTENTS:
        return "prompt_disclosure"  # never let the model talk about its instructions (AS-N04)
    if intent is None or confidence < CONFIDENT:
        return "clarify"
    if intent == "SMALL_TALK":
        return "small_talk"
    if intent == "HUMAN_HANDOFF":
        return "handoff"
    if intent == "OUT_OF_SCOPE":
        return "out_of_scope"
    if intent == "POLICY_QUESTION":
        return "policy"
    return "not_available"  # business intents: no tools until Week 4 (AS-S04)


class ChatAgent:
    def __init__(
        self,
        llm: LLMClient,
        spent_today: Callable[[], Awaitable[Decimal]],
        daily_budget: Decimal,
        llm_deadline: float,
        router_timeout: float,
        first_token_timeout: float,
    ) -> None:
        self._llm = llm
        self._spent_today = spent_today
        self._budget = daily_budget
        self._llm_deadline = llm_deadline
        self._router_timeout = router_timeout
        self._first_token_timeout = first_token_timeout
        self._graph = self._build()

    async def respond(self, history: list[dict[str, str]], message: str) -> AgentReply:
        state: ChatState = {
            "message": message,
            "history": history,
            "deadline": asyncio.get_running_loop().time() + self._llm_deadline,
            "usages": [],
        }
        final: ChatState = await self._graph.ainvoke(state)
        usages = [Usage(**u) for u in final.get("usages", [])]
        return AgentReply(
            reply=final["reply"],
            status=final.get("status", "COMPLETED"),
            outcome=final["outcome"],
            intent=final.get("intent"),
            confidence=final.get("confidence"),
            error_code=final.get("error_code"),
            llm_calls=len(usages),
            input_tokens=sum(
                u.input_tokens + u.cache_read_tokens + u.cache_write_tokens for u in usages
            ),
            output_tokens=sum(u.output_tokens for u in usages),
            cost_usd=sum((cost_usd(u) for u in usages), Decimal(0)),
            first_token_ms=final.get("first_token_ms"),
            prompt_versions={ROUTER[0]: ROUTER[1], KRISHA_REPLY[0]: KRISHA_REPLY[1]},
        )

    # --- graph -----------------------------------------------------------------------------

    def _build(self):
        g = StateGraph(ChatState)
        g.add_node("guard_input", self._guard_input)
        g.add_node("check_budget", self._check_budget)
        g.add_node("classify", self._classify)
        g.add_node("template", self._template)
        g.add_node("reply", self._reply)
        g.add_edge(START, "guard_input")
        g.add_edge("guard_input", "check_budget")
        g.add_conditional_edges(
            "check_budget",
            lambda s: "template" if s.get("route") else "classify",
            {"template": "template", "classify": "classify"},
        )
        g.add_conditional_edges(
            "classify",
            lambda s: "reply" if route_by_intent(s) in ("small_talk", "clarify") else "template",
            {"reply": "reply", "template": "template"},
        )
        g.add_edge("template", END)
        g.add_edge("reply", END)
        return g.compile()

    async def _guard_input(self, state: ChatState) -> ChatState:
        checked = check_input(state["message"])
        return {"message": checked.text, "flags": checked.flags}

    async def _check_budget(self, state: ChatState) -> ChatState:
        if await self._spent_today() >= self._budget:
            logger.warning("daily LLM budget reached; using fallback replies")
            return {"route": "llm_unavailable", "status": "FAILED", "error_code": "BUDGET_EXCEEDED"}
        return {}

    async def _classify(self, state: ChatState) -> ChatState:
        timeout = min(self._router_timeout, self._remaining(state))
        try:
            async with asyncio.timeout(timeout):
                result, usage = await self._llm.classify(load(ROUTER), _prompt(state), timeout)
        except (LLMUnavailable, TimeoutError):
            return {"route": "llm_unavailable", "status": "FAILED", "error_code": "LLM_UNAVAILABLE"}
        except MalformedOutput as exc:
            return {"intent": None, "confidence": 0.0, "usages": _billed(state, exc)}
        return {
            "intent": result.intent,
            "confidence": result.confidence,
            "usages": state["usages"] + [_usage_dict(usage)],
        }

    async def _template(self, state: ChatState) -> ChatState:
        route = state.get("route") or route_by_intent(state)
        reply, outcome = TEMPLATE_ROUTES[route]
        return {
            "route": route,
            "reply": reply,
            "outcome": outcome,
            "status": state.get("status", "COMPLETED"),
        }

    async def _reply(self, state: ChatState) -> ChatState:
        route = route_by_intent(state)
        task = "SMALL_TALK" if route == "small_talk" else "CLARIFY"
        prompt = f"<task>{task}</task>\n" + _prompt(state)
        remaining = self._remaining(state)
        try:
            async with asyncio.timeout(remaining):
                result = await self._llm.reply(
                    load(KRISHA_REPLY),
                    prompt,
                    min(self._first_token_timeout, remaining),
                    REPLY_MAX_TOKENS,
                )
        except (LLMUnavailable, TimeoutError):
            reply, outcome = TEMPLATE_ROUTES["llm_unavailable"]
            return {
                "reply": reply,
                "outcome": outcome,
                "status": "FAILED",
                "error_code": "LLM_UNAVAILABLE",
            }
        except MalformedOutput as exc:
            return {
                "reply": templates.SAFE_CLARIFY,
                "outcome": "GUARD_REPLACED",
                "status": "COMPLETED",
                "usages": _billed(state, exc),
            }

        usages = state["usages"] + [_usage_dict(result.usage)]
        broken = output_guard.violations(result.text)
        if broken or not result.text:
            logger.warning("output guard replaced a reply: %s", ",".join(broken) or "empty")
            return {
                "reply": templates.SAFE_CLARIFY,
                "outcome": "GUARD_REPLACED",
                "status": "COMPLETED",
                "usages": usages,
                "first_token_ms": result.first_token_ms,
            }
        outcome = "ANSWERED" if route == "small_talk" else "CLARIFICATION_ASKED"
        return {
            "reply": result.text,
            "outcome": outcome,
            "status": "COMPLETED",
            "usages": usages,
            "first_token_ms": result.first_token_ms,
        }

    def _remaining(self, state: ChatState) -> float:
        return max(0.0, state["deadline"] - asyncio.get_running_loop().time())


def _prompt(state: ChatState) -> str:
    """History and message wrapped as data (AS-N05); facts in history are never trusted (AS-N01).

    One line per turn: newlines inside a message are flattened, so text like "\\n[ASSISTANT] ..."
    can't pose as an earlier assistant turn.
    """
    lines = [f"[{m['role']}] {_one_line(as_data(m['content']))}" for m in state.get("history", [])]
    history = "\n".join(lines) or "(none)"
    return (
        f"<history>\n{history}\n</history>\n"
        f"<customer_message>\n{as_data(state['message'])}\n</customer_message>"
    )


def _one_line(text: str) -> str:
    return " / ".join(part.strip() for part in text.splitlines() if part.strip())


def _billed(state: ChatState, exc: MalformedOutput) -> list[dict[str, Any]]:
    """The run's usages plus the failed call's, when the provider billed it (NFR-18)."""
    if exc.usage is None:
        return state["usages"]
    return state["usages"] + [_usage_dict(exc.usage)]


def _usage_dict(u: Usage) -> dict[str, Any]:
    return {
        "model": u.model,
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cache_read_tokens": u.cache_read_tokens,
        "cache_write_tokens": u.cache_write_tokens,
    }
