"""Tests for pr_size.py, which decides whether a change needs /simplify and the architecture review."""

import subprocess

import pytest
from pr_size import changed_files, classify


def test_small_change_in_one_service_is_small():
    assert classify([("ai-orchestrator/app/api/chat.py", 40), ("ai-orchestrator/tests/test_chat.py", 60)]) == []


@pytest.mark.parametrize(("lines", "large"), [(400, False), (401, True)])
def test_line_limit(lines, large):
    assert bool(classify([("ai-orchestrator/app/api/chat.py", lines)])) is large


@pytest.mark.parametrize(("count", "large"), [(10, False), (11, True)])
def test_file_limit(count, large):
    assert bool(classify([(f"docs/{i}.md", 1) for i in range(count)])) is large


def test_two_services_are_large():
    reasons = classify([("ai-orchestrator/app/api/chat.py", 1), ("backend/business-api/internal/orders/get.go", 1)])
    assert reasons == ["touches 2 services: ai-orchestrator, business-api"]


@pytest.mark.parametrize(
    "path",
    [
        "backend/business-api/internal/auth/jwt.go",
        "ai-orchestrator/app/auth/token.py",
        "ai-orchestrator/app/prompts/system.md",
        "ai-orchestrator/app/graphs/chat.py",
        "ai-orchestrator/app/tools/orders.py",
        "ai-orchestrator/app/guardrails/pii.py",
        "backend/business-api/migrations/000009_x.up.sql",
        "backend/business-api/internal/refunds/create.go",
        "backend/business-api/internal/payments/webhook.go",
        "backend/business-api/internal/orders/cancel.go",
        "ai-orchestrator/app/rag/search.py",
    ],
)
def test_sensitive_path_is_large_at_any_size(path):
    assert classify([(path, 1)]) == [f"sensitive path: {path}"]


def test_eval_case_alone_is_small():
    assert classify([("evaluation/scenarios/orders/S01-009-new.yaml", 30)]) == []


def test_generated_and_lock_files_do_not_count():
    assert (
        classify([("backend/business-api/internal/api/types.gen.go", 5000), ("backend/business-api/go.sum", 900)]) == []
    )


def test_changed_files_counts_committed_uncommitted_and_new_files(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    def commit():
        git("add", ".")
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--no-verify", "-m", "x")

    git("init", "-q", "-b", "main")
    (tmp_path / "a.txt").write_text("1\n")
    (tmp_path / "b.txt").write_text("1\n")
    commit()
    git("switch", "-q", "-c", "work")
    (tmp_path / "a.txt").write_text("1\n2\n")
    commit()
    (tmp_path / "b.txt").write_text("1\n2\n3\n")
    (tmp_path / "new file.txt").write_text("1\n2\n3\n4\n")
    assert sorted(changed_files("main", tmp_path)) == [("a.txt", 1), ("b.txt", 2), ("new file.txt", 4)]
