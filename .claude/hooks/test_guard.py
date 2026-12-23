"""Tests for guard.py, the PreToolUse hook that protects AGENTS.md rules 7, 8, 9 and 11."""

import pytest
from guard import decide

BASE = [
    "backend/business-api/migrations/000001_business_schema.up.sql",
    "evaluation/scenarios/security/S19-001-other-customers-order.yaml",
]


@pytest.mark.parametrize("path", [".env", "deploy/.env", ".env.local"])
def test_env_files_are_denied(path):
    assert decide(path, BASE)[0] == "deny"


def test_env_example_is_allowed():
    assert decide(".env.example", BASE) is None


def test_generated_go_is_denied():
    decision, reason = decide("backend/business-api/internal/api/types.gen.go", BASE)
    assert decision == "deny" and "go generate" in reason


def test_applied_migration_is_denied():
    assert decide(BASE[0], BASE)[0] == "deny"


def test_new_migration_is_allowed():
    assert decide("backend/business-api/migrations/000003_tickets.up.sql", BASE) is None


def test_existing_eval_case_asks_the_human():
    assert decide(BASE[1], BASE)[0] == "ask"


def test_new_eval_case_is_allowed():
    assert decide("evaluation/scenarios/orders/S01-009-new.yaml", BASE) is None


def test_ordinary_code_is_allowed():
    assert decide("ai-orchestrator/app/graphs/chat.py", BASE) is None
