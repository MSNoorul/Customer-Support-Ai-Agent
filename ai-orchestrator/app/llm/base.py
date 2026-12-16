"""The LLM interface the graph depends on. Unit tests use a fake; evals use Claude."""

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, Field

# docs/requirements.md §4 minus OPS_ANALYTICS: staff intents can't be returned for a customer
# because they are not in the schema the router is constrained to (AS-S01).
CustomerIntent = Literal[
    "ORDER_STATUS",
    "ORDER_DELAY",
    "CANCEL_ORDER",
    "REFUND_STATUS",
    "REFUND_REQUEST",
    "PAYMENT_ISSUE",
    "FOOD_COMPLAINT",
    "RESTAURANT_INFO",
    "POLICY_QUESTION",
    "HUMAN_HANDOFF",
    "SMALL_TALK",
    "OUT_OF_SCOPE",
    "UNAUTHORIZED_REQUEST",
]


class IntentResult(BaseModel):
    intent: CustomerIntent
    confidence: float = Field(ge=0.0, le=1.0)


@dataclass(frozen=True)
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass(frozen=True)
class ReplyResult:
    text: str
    usage: Usage
    first_token_ms: int | None = None


class LLMUnavailable(Exception):
    """Timeout, rate limit, 5xx or connection failure: use the fallback reply (NFR-20)."""


class MalformedOutput(Exception):
    """The model answered, but not in a usable form (bad JSON, refusal): treat as low confidence.

    The call was still billed, so `usage` carries what the provider reported, when it did; the
    graph records it so refusals count toward the daily budget and the run's call limit (NFR-18).
    """

    def __init__(self, message: str, usage: Usage | None = None) -> None:
        super().__init__(message)
        self.usage = usage


class LLMClient(Protocol):
    async def classify(
        self, system: str, prompt: str, time_limit: float
    ) -> tuple[IntentResult, Usage]:
        """Classify one customer turn. Raises LLMUnavailable or MalformedOutput."""
        ...

    async def reply(
        self, system: str, prompt: str, first_token_timeout: float, max_tokens: int
    ) -> ReplyResult:
        """Write a whole reply (buffered in Week 2). Raises LLMUnavailable or MalformedOutput."""
        ...

    async def close(self) -> None: ...
