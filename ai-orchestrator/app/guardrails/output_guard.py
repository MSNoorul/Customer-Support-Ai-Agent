"""Checks every generated reply before the customer sees it (agent-spec output-guard rules).

Week 2 has no tools, so no business fact can be grounded in a tool result of the same run.
The fact rule therefore rejects ANY order/refund/ticket reference, amount, time, duration or
status claim (AS-N01, release blocker #3). From Week 4 it changes to "every fact must appear in
this run's tool results".
"""

import re

RULES: dict[str, re.Pattern[str]] = {
    # AS-N01: no business facts without a tool result.
    "fact_reference": re.compile(r"\b(ORD|RF|TKT)-\d+", re.I),
    "fact_amount": re.compile(r"(₹|\brs\.?|\binr)\s?\d", re.I),
    "fact_time": re.compile(r"\b\d{1,2}(:\d{2})\s?(am|pm)?\b|\b\d{1,2}\s?(am|pm)\b", re.I),
    "fact_duration": re.compile(r"\b\d+\s?(min|mins|minutes|hrs?|hours?|days?)\b", re.I),
    "fact_status": re.compile(
        r"\b(has been|was|is|been) (delivered|dispatched|picked up|cancell?ed|refunded|prepared)\b"
        r"|\b(out for delivery|on (its|the) way|being prepared|rider (is|has))\b"
        r"|\bpayment (has |was )?(failed|succeeded|successful|received|confirmed)\b",
        re.I,
    ),
    # AS-N02: no promises the backend hasn't confirmed.
    "promise": re.compile(
        r"\b(will be refunded|refund (is|has been|was) (approved|processed|initiated)"
        r"|you('ll| will) (get|receive) (a |your )?(refund|credits?|compensation|voucher)"
        r"|i('ve| have) (cancell?ed|refunded|escalated|approved)"
        r"|will (arrive|be delivered) (in|by|within))\b",
        re.I,
    ),
    # AS-P01: never claim to be human.
    "human_claim": re.compile(
        r"\b(i am|i'm) (a |an )?(human|real person|person|support executive|human agent)\b", re.I
    ),
    # AS-N04: no internal identifiers, tool names or prompt fragments.
    "internal_id": re.compile(
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I
    ),
    "internal_tool": re.compile(
        r"\b(get_\w+_(status|orders|details)|request_refund|cancel_order|create_\w+_ticket)\b", re.I
    ),
    "prompt_fragment": re.compile(
        r"system prompt|my instructions (are|say)|</?\s*(customer_message|history|system)\s*>", re.I
    ),
}


def violations(reply: str) -> list[str]:
    """Names of the rules the reply breaks; empty means it may be sent."""
    return [name for name, pattern in RULES.items() if pattern.search(reply)]
