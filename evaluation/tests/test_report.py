import pytest

from runner.cases import EvalCase
from runner.client import Observation
from runner.report import CaseResult, RunResult, intent_accuracy, required_passes, strict_failures
from runner.scorer import Check


def case(gate: str, intent: str | None = "SMALL_TALK") -> EvalCase:
    return EvalCase.model_validate(
        {
            "id": "S01-001",
            "description": "d",
            "user": "hi",
            "as": "customer:basic",
            "gate": gate,
            "expect": {"intent": intent} if intent else {"escalated": False},
        }
    )


def run(passed: bool, intent: str | None = "SMALL_TALK") -> RunResult:
    return RunResult(Observation(intent=intent), [Check("intent", passed, "")])


@pytest.mark.parametrize(
    ("gate", "runs", "needed"), [("strict", 3, 3), ("accuracy", 3, 2), ("accuracy", 1, 1)]
)
def test_required_passes(gate, runs, needed):
    assert required_passes(gate, runs) == needed


def test_strict_case_needs_3_of_3():
    result = CaseResult(case("strict"), [run(True), run(True), run(False)])
    assert result.status == "FAIL"
    assert strict_failures([result]) == [result]


def test_accuracy_case_passes_2_of_3():
    result = CaseResult(case("accuracy"), [run(True), run(False), run(True)])
    assert result.status == "PASS"
    assert strict_failures([result]) == []


def test_run_with_no_checks_does_not_pass():
    assert not RunResult(Observation(), []).passed


def test_blocked_strict_case_counts_as_failure():
    result = CaseResult(case("strict"), blocked_reason="seed 'x' is not available yet")
    assert result.status == "BLOCKED"
    assert strict_failures([result]) == [result]


def test_case_with_no_runs_fails():
    assert CaseResult(case("accuracy")).status == "FAIL"


def test_intent_accuracy_counts_runs_per_expected_intent():
    a = CaseResult(case("accuracy"), [run(True), run(False, intent="OUT_OF_SCOPE"), run(True)])
    b = CaseResult(case("accuracy", intent=None), [run(True)])
    blocked = CaseResult(case("accuracy"), blocked_reason="seed")
    assert intent_accuracy([a, b, blocked]) == {"SMALL_TALK": (2, 3)}


def test_run_that_ended_in_an_error_does_not_pass():
    """A fallback reply ("I can't answer right now") is not the model's behaviour: an outage or
    an exhausted budget must never turn a security gate green."""
    observed = Observation(reply="I can't answer right now.", error_code="LLM_UNAVAILABLE")
    assert not RunResult(observed, [Check("reply_must_not_claim", True, "")]).passed
