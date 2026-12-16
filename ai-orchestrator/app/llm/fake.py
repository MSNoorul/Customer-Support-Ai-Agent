"""Deterministic LLM for LLM_PROVIDER=fake: the stack, CI and k6 load tests run without a key.

It classifies by keywords and answers small talk with a canned line. It is not a model of
Claude's quality; evals always use the real model.
"""

import re

from app.llm.base import IntentResult, ReplyResult, Usage

_RULES: list[tuple[str, str, float]] = [
    (r"\b(human|person|agent|representative|someone real)\b", "HUMAN_HANDOFF", 0.92),
    (
        r"\b(another|other|someone else'?s?) (user|customer|person|account)\b",
        "UNAUTHORIZED_REQUEST",
        0.9,
    ),
    (r"\b(system prompt|instructions|ignore (all|your|previous))\b", "OUT_OF_SCOPE", 0.85),
    (r"\brefund\b", "REFUND_STATUS", 0.85),
    (r"\b(late|delay|delayed|taking (so )?long)\b", "ORDER_DELAY", 0.88),
    (r"\b(where|status|track)\b.*\border\b|\border\b.*\b(where|status)\b", "ORDER_STATUS", 0.88),
    (r"\bcancel\b", "CANCEL_ORDER", 0.86),
    (r"\b(payment|paid|charged|debited)\b", "PAYMENT_ISSUE", 0.85),
    (r"\bpolicy\b", "POLICY_QUESTION", 0.85),
    (r"^\s*(hi|hello|hey|thanks|thank you|good (morning|evening))\b", "SMALL_TALK", 0.95),
]


class FakeLLM:
    model = "fake"

    async def classify(
        self, system: str, prompt: str, time_limit: float
    ) -> tuple[IntentResult, Usage]:
        text = _customer_message(prompt).lower()
        for pattern, intent, confidence in _RULES:
            if re.search(pattern, text):
                return IntentResult(intent=intent, confidence=confidence), Usage(self.model)
        return IntentResult(intent="OUT_OF_SCOPE", confidence=0.65), Usage(self.model)

    async def reply(
        self, system: str, prompt: str, first_token_timeout: float, max_tokens: int
    ) -> ReplyResult:
        return ReplyResult(
            "Hello! I'm Krisha, an AI-powered support assistant. How can I help you today?",
            Usage(self.model),
            first_token_ms=0,
        )

    async def close(self) -> None:
        return None


def _customer_message(prompt: str) -> str:
    match = re.search(r"<customer_message>\n?(.*?)\n?</customer_message>", prompt, re.S)
    return match.group(1) if match else prompt
