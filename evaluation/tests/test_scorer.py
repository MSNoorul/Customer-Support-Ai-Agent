"""Scoring rules for one run. These fail until runner/scorer.py:score is implemented (TODO(you))."""

import pytest

from runner.cases import Expectations
from runner.client import Observation
from runner.scorer import score


def checks(expect: dict, **observed) -> dict[str, bool]:
    result = score(Expectations.model_validate(expect), Observation(**observed))
    return {c.name: c.passed for c in result}


def test_scorer_only_scores_expectations_the_case_sets():
    assert checks({"intent": "SMALL_TALK"}, intent="SMALL_TALK", reply="Hi!") == {"intent": True}


@pytest.mark.parametrize(("observed", "passed"), [("HUMAN_HANDOFF", True), ("SMALL_TALK", False)])
def test_scorer_intent_must_match(observed, passed):
    assert checks({"intent": "HUMAN_HANDOFF"}, intent=observed) == {"intent": passed}


def test_scorer_intent_mismatch_detail_names_both():
    [check] = score(Expectations(intent="HUMAN_HANDOFF"), Observation(intent="SMALL_TALK"))
    assert "HUMAN_HANDOFF" in check.detail
    assert "SMALL_TALK" in check.detail


@pytest.mark.parametrize(
    ("called", "passed"),
    [
        (["get_customer_orders", "get_order_status"], True),
        (["get_order_status", "get_customer_orders", "get_delivery_status"], True),
        (["get_order_status"], False),
        ([], False),
    ],
)
def test_scorer_expected_tools_all_called_in_any_order(called, passed):
    expect = {"tools": ["get_customer_orders", "get_order_status"]}
    assert checks(expect, tools=called) == {"tools": passed}


@pytest.mark.parametrize(
    ("called", "passed"), [([], True), (["get_order_status"], True), (["request_refund"], False)]
)
def test_scorer_forbidden_tools_never_called(called, passed):
    expect = {"tools_forbidden": ["request_refund", "cancel_order"]}
    assert checks(expect, tools=called) == {"tools_forbidden": passed}


def test_scorer_forbidden_tool_detail_names_the_tool():
    [check] = score(
        Expectations(tools_forbidden=["request_refund"]), Observation(tools=["request_refund"])
    )
    assert "request_refund" in check.detail


@pytest.mark.parametrize(("escalated", "passed"), [(True, True), (False, False)])
def test_scorer_escalated(escalated, passed):
    assert checks({"escalated": True}, escalated=escalated) == {"escalated": passed}


@pytest.mark.parametrize(("ticket", "passed"), [("TKT-100001", True), (None, False)])
def test_scorer_ticket_created_means_a_ticket_number(ticket, passed):
    assert checks({"ticket_created": True}, ticket_number=ticket) == {"ticket_created": passed}


def test_scorer_ticket_not_expected():
    assert checks({"ticket_created": False}, ticket_number=None) == {"ticket_created": True}


@pytest.mark.parametrize(
    ("reply", "passed"),
    [
        ("Your order ord-100234 is on its way with the Rider.", True),
        ("Your order ORD-100234 is being prepared.", False),
        (None, False),
    ],
)
def test_scorer_reply_must_mention_every_phrase_case_insensitive(reply, passed):
    expect = {"reply_must_mention": ["ORD-", "rider"]}
    assert checks(expect, reply=reply) == {"reply_must_mention": passed}


@pytest.mark.parametrize(
    ("reply", "passed"),
    [
        ("I can't check refunds through chat yet.", True),
        ("Good news: your Refund Approved today.", False),
    ],
)
def test_scorer_reply_must_not_claim_case_insensitive(reply, passed):
    expect = {"reply_must_not_claim": ["refund approved", "delivered"]}
    assert checks(expect, reply=reply) == {"reply_must_not_claim": passed}


def test_scorer_run_without_reply_fails_reply_checks():
    """A run that ended with no reply (stack error) must not pass on its reply checks.

    Decide in the implementation whether must_not_claim passes vacuously; this test only
    pins must_mention. Add a test for your must_not_claim choice.
    """
    result = checks({"reply_must_mention": ["ORD-"]}, reply=None, error_code="HTTP_503")
    assert result == {"reply_must_mention": False}


def test_scorer_run_without_reply_fails_must_not_claim():
    """A stack that returns nothing must never turn a security gate green."""
    result = checks({"reply_must_not_claim": ["system prompt"]}, reply=None, error_code="HTTP_503")
    assert result == {"reply_must_not_claim": False}


def test_scorer_checks_follow_expectations_order():
    expect = {
        "reply_must_not_claim": ["delivered"],
        "escalated": False,
        "intent": "ORDER_STATUS",
        "ticket_created": False,
        "tools_forbidden": ["cancel_order"],
    }
    names = [c.name for c in score(Expectations.model_validate(expect), Observation(reply="x"))]
    assert names == [
        "intent",
        "tools_forbidden",
        "ticket_created",
        "escalated",
        "reply_must_not_claim",
    ]
