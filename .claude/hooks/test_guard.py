"""Tests for guard.py, the PreToolUse hook that protects AGENTS.md rules 7, 8, 9 and 11."""

import io
import json
import subprocess

import guard
import pytest
from guard import decide as _decide

BASE = [
    "backend/business-api/migrations/000001_business_schema.up.sql",
    "evaluation/scenarios/security/S19-001-other-customers-order.yaml",
]


def decide(path, base):
    return _decide(path, lambda: base)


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


@pytest.fixture
def project(tmp_path):
    """A repo with one applied migration and one eval case, plus a linked worktree inside it."""

    def git(*args):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    root = tmp_path / "repo"
    root.mkdir()
    git("init", "-q", "-b", "main")
    for name in BASE:
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--no-verify", "-m", "base")
    git("worktree", "add", "-q", "-b", "feat/1-x", ".claude/worktrees/feat-1-x")
    return root, root / ".claude" / "worktrees" / "feat-1-x"


def run_hook(monkeypatch, capsys, project_dir, file):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project_dir))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"tool_input": {"file_path": str(file)}})))
    assert guard.main() == 0
    out = capsys.readouterr().out
    return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else None


@pytest.mark.parametrize(("name", "expected"), [(BASE[0], "deny"), (BASE[1], "ask")])
def test_session_in_main_folder_guards_worktree_files(project, monkeypatch, capsys, name, expected):
    root, worktree = project
    assert run_hook(monkeypatch, capsys, root, root / name) == expected
    assert run_hook(monkeypatch, capsys, root, worktree / name) == expected


def test_session_in_worktree_guards_main_folder_files(project, monkeypatch, capsys):
    root, worktree = project
    assert run_hook(monkeypatch, capsys, worktree, worktree / BASE[0]) == "deny"
    assert run_hook(monkeypatch, capsys, worktree, root / BASE[0]) == "deny"


def test_new_file_in_a_new_worktree_folder_is_allowed(project, monkeypatch, capsys):
    root, worktree = project
    assert run_hook(monkeypatch, capsys, root, worktree / "frontend" / "new" / "app.css") is None


def test_files_of_another_repo_are_not_guarded(project, monkeypatch, capsys, tmp_path):
    root, _ = project
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", str(other)], check=True, capture_output=True)
    assert run_hook(monkeypatch, capsys, root, other / ".env") is None
