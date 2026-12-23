"""Tests for check_migrations.py (AGENTS.md rule 7: forward-only, never edit an applied migration)."""

import pytest
from check_migrations import check

BIZ = "backend/business-api/migrations"
AI = "ai-orchestrator/migrations"
BASE = [f"{BIZ}/000001_business_schema.up.sql", f"{BIZ}/000002_analytics_views.up.sql", f"{AI}/000001_ai_schema.up.sql"]


def test_new_migration_with_next_number_passes():
    assert check([("A", f"{BIZ}/000003_add_tickets.up.sql")], BASE) == []


@pytest.mark.parametrize("status", ["M", "D", "R100"])
def test_changing_an_applied_migration_fails(status):
    errors = check([(status, f"{BIZ}/000001_business_schema.up.sql")], BASE)
    assert errors and "applied" in errors[0]


@pytest.mark.parametrize(
    "name", ["3_add.up.sql", "000003-add.up.sql", "000003_Add.up.sql", "000003_add.sql", "000003_add.down.sql"]
)
def test_bad_file_name_fails(name):
    assert check([("A", f"{BIZ}/{name}")], BASE)


def test_number_must_be_after_existing_ones():
    errors = check([("A", f"{BIZ}/000002_late.up.sql")], BASE)
    assert any("after" in e for e in errors)


def test_numbers_are_per_service():
    assert check([("A", f"{AI}/000002_chat.up.sql")], BASE) == []


def test_files_outside_migrations_are_ignored():
    assert check([("M", "backend/business-api/internal/orders/service.go")], BASE) == []


def test_editing_a_migration_added_in_the_same_branch_is_fine():
    assert check([("A", f"{AI}/000002_new.up.sql")], BASE) == []


def test_number_000000_on_a_new_service_reports_cleanly():
    errors = check([("A", "svc/migrations/000000_init.up.sql")], BASE)
    assert errors and "after" in errors[0]


def test_two_new_migrations_with_the_same_number_fail():
    errors = check([("A", f"{BIZ}/000003_a.up.sql"), ("A", f"{BIZ}/000003_b.up.sql")], BASE)
    assert any("duplicate" in e for e in errors)


def test_renamed_into_a_bad_name_is_checked():
    assert check([("R100", f"{BIZ}/000003_ok.up.sql", f"{BIZ}/3_bad.up.sql")], BASE)
