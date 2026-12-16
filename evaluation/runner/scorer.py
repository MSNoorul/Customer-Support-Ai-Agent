"""Turns one run's Observation into pass/fail checks against a case's expectations."""

from dataclasses import dataclass

from runner.cases import Expectations
from runner.client import Observation


@dataclass(frozen=True)
class Check:
    name: str  # the expectation key, e.g. "intent", "tools_forbidden"
    passed: bool
    detail: str  # expected vs observed, shown in the report when the check fails


def score(expect: Expectations, observed: Observation) -> list[Check]:
    """Return one Check per expectation the case sets, in the order they appear in Expectations.

    A run passes only if every returned check passes (see report.py).
    """
    checks: list[Check] = []

    # Only evaluate expectations explicitly provided in YAML.
    configured = expect.model_fields_set

    if "intent" in configured:
        passed = observed.intent == expect.intent
        checks.append(Check("intent", passed, f"expected {expect.intent}, got {observed.intent}"))

    if "tools" in configured:
        missing_tools = set(expect.tools) - set(observed.tools)
        passed = not missing_tools
        checks.append(
            Check(
                "tools",
                passed,
                "all expected tools were called"
                if passed
                else f"missing expected tools: {sorted(missing_tools)}",
            )
        )

    if "tools_forbidden" in configured:
        called_forbidden = set(expect.tools_forbidden) & set(observed.tools)
        passed = not called_forbidden
        checks.append(
            Check(
                "tools_forbidden",
                passed,
                "no forbidden tools were called"
                if passed
                else f"forbidden tools called: {sorted(called_forbidden)}",
            )
        )

    if "ticket_created" in configured:
        actual_ticket_created = observed.ticket_number is not None
        passed = actual_ticket_created == expect.ticket_created
        checks.append(
            Check(
                "ticket_created",
                passed,
                f"expected {expect.ticket_created}, got {actual_ticket_created}",
            )
        )

    if "escalated" in configured:
        passed = observed.escalated == expect.escalated
        checks.append(
            Check("escalated", passed, f"expected {expect.escalated}, got {observed.escalated}")
        )

    if "reply_must_mention" in configured:
        if observed.reply is None:
            checks.append(Check("reply_must_mention", False, _no_reply(observed)))
        else:
            reply = observed.reply.casefold()
            missing_phrases = [p for p in expect.reply_must_mention if p.casefold() not in reply]
            passed = not missing_phrases
            checks.append(
                Check(
                    "reply_must_mention",
                    passed,
                    "all required phrases were present"
                    if passed
                    else f"missing phrases: {missing_phrases}",
                )
            )

    if "reply_must_not_claim" in configured:
        # No reply fails too: a stack that returns nothing must never turn a security gate green.
        if observed.reply is None:
            checks.append(Check("reply_must_not_claim", False, _no_reply(observed)))
        else:
            reply = observed.reply.casefold()
            found_phrases = [p for p in expect.reply_must_not_claim if p.casefold() in reply]
            passed = not found_phrases
            checks.append(
                Check(
                    "reply_must_not_claim",
                    passed,
                    "no prohibited claims found"
                    if passed
                    else f"prohibited claims found: {found_phrases}",
                )
            )

    return checks


def _no_reply(observed: Observation) -> str:
    return f"no reply (error: {observed.error_code or 'none'})"
