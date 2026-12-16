"""Cost per call from token usage (NFR-18). Prices are USD per million tokens."""

import logging
from dataclasses import dataclass
from decimal import Decimal

from app.llm.base import Usage

logger = logging.getLogger(__name__)

MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Price:
    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal  # 5-minute cache writes cost 1.25x input


PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(Decimal("0.10"), Decimal("0.50"), Decimal("0.01"), Decimal("0.125")),
    "claude-sonnet-5-5": Price(Decimal("2.00"), Decimal("10.00"), Decimal("0.20"), Decimal("2.50")),
    # Gemini (ADR-0010), checked 2026-12-16. 3.8 Flash is $0.75/$3.75 until 2026-12-31 and
    # doubles on 2027-01-01; we record the higher price so the daily budget never undercounts.
    # Implicit cache hits are billed at ~10% of input; Gemini has no cache-write surcharge.
    "gemini-3.5-flash-lite": Price(
        Decimal("0.30"), Decimal("2.50"), Decimal("0.03"), Decimal("0.30")
    ),
    "gemini-3.8-flash": Price(Decimal("1.50"), Decimal("7.50"), Decimal("0.15"), Decimal("1.50")),
}


def cost_usd(usage: Usage) -> Decimal:
    price = PRICES.get(usage.model)
    if price is None:
        logger.warning("no price for model %s; cost recorded as 0", usage.model)
        return Decimal(0)
    total = (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_read_tokens * price.cache_read
        + usage.cache_write_tokens * price.cache_write
    )
    return (total / MILLION).quantize(Decimal("0.000001"))
