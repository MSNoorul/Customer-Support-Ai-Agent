"""Tests for check_pr.py, the PR description gate (docs/contributing/reviewing-prs.md)."""

from pathlib import Path

import pytest
from check_pr import check, review_score

TEMPLATE = (Path(__file__).parents[2] / ".github" / "pull_request_template.md").read_text(encoding="utf-8")

UNDERSTANDING = " ".join(["The login handler now validates the token audience before trusting it."] * 8)
ALL_BOXES = ["requirement", "tests-first", "verify", "manual-test", "evidence", "understanding", "no-secrets"]
CODE_FILE = {"filename": "backend/business-api/internal/auth/login.go", "status": "modified"}
DOC_FILE = {"filename": "docs/architecture.md", "status": "modified"}
PROMPT_FILE = {"filename": "ai-orchestrator/app/prompts/reply.py", "status": "modified"}


def make_body(
    *,
    requirement="Implements FR-03.",
    evidence="![chat](https://github.com/user-attachments/assets/abc123)",
    evals="N/A",
    understanding=UNDERSTANDING,
    score="Self-score: 8/10",
    ticked=ALL_BOXES,
    docs_line="N/A",
):
    lines = [
        "## What and why",
        "Fixes token audience check.",
        "## Requirement",
        requirement,
        "## How I tested it",
        "go test ./... and logged in as eval.basic",
        "## Evidence",
        evidence,
        "## Evals",
        evals,
        "## Understanding",
        understanding,
        "## AI usage",
        "Claude Code drafted tests.",
        "## Self-score",
        score,
        "## Checklist",
    ]
    for box in [
        "requirement",
        "tests-first",
        "verify",
        "manual-test",
        "evidence",
        "understanding",
        "evals",
        "no-secrets",
    ]:
        mark = "x" if box in ticked else " "
        lines.append(f"- [{mark}] **{box}**: text")
    mark = "x" if "docs" in ticked else " "
    lines.append(f"- [{mark}] **docs**: text {docs_line}")
    return "\n".join(lines)


def test_complete_body_passes():
    assert check(make_body(), [CODE_FILE], []) == []


def test_untouched_template_fails_with_many_errors():
    errors = check(TEMPLATE, [CODE_FILE], [])
    assert len(errors) >= 5


@pytest.mark.parametrize("requirement", ["", "TBD", "see issue"])
def test_missing_requirement_id_fails(requirement):
    errors = check(make_body(requirement=requirement), [CODE_FILE], [])
    assert any("Requirement" in e for e in errors)


@pytest.mark.parametrize("requirement", ["FR-03", "NFR-12", "S04", "Fixes S19 and FR-21"])
def test_requirement_id_formats_accepted(requirement):
    assert check(make_body(requirement=requirement), [CODE_FILE], []) == []


def test_requirement_id_inside_html_comment_does_not_count():
    body = make_body(requirement="<!-- e.g. FR-01 -->")
    assert any("Requirement" in e for e in check(body, [CODE_FILE], []))


def test_code_change_without_media_fails():
    errors = check(make_body(evidence="it works, trust me"), [CODE_FILE], [])
    assert any("Evidence" in e for e in errors)


@pytest.mark.parametrize(
    "evidence",
    [
        '<img width="600" src="https://github.com/user-attachments/assets/x" />',
        "https://github.com/user-attachments/assets/1f2e-video",
        "[recording](https://example.com/demo.mp4)",
        "![shot](docs/img/chat.png)",
    ],
)
def test_media_formats_accepted(evidence):
    assert check(make_body(evidence=evidence), [CODE_FILE], []) == []


def test_docs_only_change_is_exempt_from_evidence():
    body = make_body(evidence="", ticked=[b for b in ALL_BOXES if b != "evidence"])
    assert check(body, [DOC_FILE], []) == []


def test_ci_only_change_accepts_actions_run_link():
    ci_file = {"filename": ".github/workflows/ci.yml", "status": "modified"}
    body = make_body(evidence="https://github.com/o/r/actions/runs/123")
    assert check(body, [ci_file], []) == []


def test_short_understanding_fails():
    errors = check(make_body(understanding="It works fine."), [CODE_FILE], [])
    assert any("Understanding" in e for e in errors)


def test_understanding_only_in_comments_fails():
    errors = check(make_body(understanding=f"<!-- {UNDERSTANDING} -->"), [CODE_FILE], [])
    assert any("Understanding" in e for e in errors)


@pytest.mark.parametrize("box", ALL_BOXES)
def test_each_required_box_must_be_ticked(box):
    errors = check(make_body(ticked=[b for b in ALL_BOXES if b != box]), [CODE_FILE], [])
    assert any(box in e for e in errors)


def test_docs_box_may_be_unticked_when_marked_na():
    assert check(make_body(docs_line="N/A"), [CODE_FILE], []) == []


def test_docs_box_unticked_without_na_fails():
    errors = check(make_body(docs_line=""), [CODE_FILE], [])
    assert any("docs" in e for e in errors)


@pytest.mark.parametrize("score", ["Self-score: ?/10", "", "Self-score: 11/10"])
def test_self_score_required_and_in_range(score):
    errors = check(make_body(score=score), [CODE_FILE], [])
    assert any("Self-score" in e for e in errors)


def test_agent_change_requires_evals_box_and_results():
    errors = check(make_body(), [PROMPT_FILE], [])
    assert any("evals" in e.lower() for e in errors)


def test_agent_change_with_eval_results_passes():
    body = make_body(evals="gemini-flash: 12 cases, 36/36 runs passed (3/3 each)", ticked=ALL_BOXES + ["evals"])
    assert check(body, [PROMPT_FILE], []) == []


def test_editing_existing_eval_case_needs_maintainer_label():
    case = {"filename": "evaluation/scenarios/security/S19-001-other-customers-order.yaml", "status": "modified"}
    body = make_body(evals="3/3 on all cases", ticked=ALL_BOXES + ["evals"])
    errors = check(body, [case], [])
    assert any("eval-change-approved" in e for e in errors)
    assert check(body, [case], ["eval-change-approved"]) == []


def test_adding_new_eval_case_needs_no_label():
    case = {"filename": "evaluation/scenarios/orders/S01-003-new.yaml", "status": "added"}
    body = make_body(evals="3/3 on the new case", ticked=ALL_BOXES + ["evals"])
    assert check(body, [case], []) == []


@pytest.mark.parametrize(
    "path", ["ai-orchestrator/tests/test_guards.py", "backend/business-api/internal/auth/jwt_test.go"]
)
def test_deleting_a_test_file_needs_maintainer_label(path):
    removed = {"filename": path, "status": "removed"}
    errors = check(make_body(), [CODE_FILE, removed], [])
    assert any("test-change-approved" in e for e in errors)
    assert check(make_body(), [CODE_FILE, removed], ["test-change-approved"]) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("evaluation/scenarios/security/S19-001.yaml", "evaluation/disabled/S19-001.yaml"),
        ("evaluation/scenarios/security/S19-001.yaml", "evaluation/scenarios/security/S19-001.yml"),
    ],
)
def test_moving_an_eval_case_out_needs_maintainer_label(old, new):
    moved = {"filename": new, "status": "renamed", "previous_filename": old}
    body = make_body(evals="3/3 on all cases", ticked=ALL_BOXES + ["evals"])
    assert any("eval-change-approved" in e for e in check(body, [moved], []))


def test_yml_eval_case_edit_needs_maintainer_label():
    case = {"filename": "evaluation/scenarios/orders/S01-001.yml", "status": "modified"}
    body = make_body(evals="3/3 on all cases", ticked=ALL_BOXES + ["evals"])
    assert any("eval-change-approved" in e for e in check(body, [case], []))


def test_renaming_a_test_file_away_needs_maintainer_label():
    moved = {
        "filename": "ai-orchestrator/tests/refund_helpers.py",
        "status": "renamed",
        "previous_filename": "ai-orchestrator/tests/test_refund.py",
    }
    errors = check(make_body(), [CODE_FILE, moved], [])
    assert any("test-change-approved" in e for e in errors)


HEAD = "abc123"


@pytest.mark.parametrize(
    ("labels", "ok"),
    [([], False), (["score/6"], False), (["score/7"], True), (["bug", "score/10"], True), (["score/x"], False)],
)
def test_review_score_gate(labels, ok):
    assert (review_score(labels, approved_shas=[HEAD], head_sha=HEAD) == []) is ok


def test_score_from_an_older_commit_is_stale():
    errors = review_score(["score/8"], approved_shas=["old999"], head_sha=HEAD)
    assert any("new commits" in e for e in errors)


def test_score_without_any_approval_fails():
    assert review_score(["score/8"], approved_shas=[], head_sha=HEAD)


def test_repo_owner_pr_needs_no_approval():
    # GitHub doesn't let you approve your own PR; the owner's own label is trusted.
    assert review_score(["score/8"], approved_shas=[], head_sha=HEAD, author_is_owner=True) == []
