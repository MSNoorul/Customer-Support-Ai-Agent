"""PR description gate. Runs in .github/workflows/pr-checks.yml.

Checks that the PR body follows .github/pull_request_template.md: a requirement ID, evidence,
an Understanding section written by the contributor, the checklist, a self-score, and eval
results when agent behaviour changed. Also enforces AGENTS.md rule 11: changing an existing
eval case or deleting a test needs a maintainer label.

Usage in CI:  python scripts/ci/check_pr.py           (reads env, see main())
              python scripts/ci/check_pr.py --score   (review score gate only)
Locally:      python scripts/ci/check_pr.py --body-file body.md [--base origin/main]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request

REQUIRED_BOXES = ["requirement", "tests-first", "verify", "manual-test", "evidence", "understanding", "no-secrets"]
MIN_UNDERSTANDING_WORDS = 60
MERGE_SCORE = 7

REQUIREMENT_RE = re.compile(r"\b(?:N?FR-\d{2,}|S\d{2})\b")
MEDIA_RE = re.compile(
    r"!\[[^\]]*\]\([^)]+\)"  # markdown image
    r"|<img\b|<video\b"
    r"|https://github\.com/user-attachments/"
    r"|\S+\.(?:png|jpe?g|gif|webp|mp4|mov|webm)\b",
    re.IGNORECASE,
)
ACTIONS_RUN_RE = re.compile(r"https://github\.com/\S+/actions/runs/\d+")
BOX_RE = re.compile(r"^\s*-\s*\[([ xX])\]\s*\*\*([a-z-]+)\*\*(.*)$", re.MULTILINE)
SCORE_RE = re.compile(r"Self-score:\s*(\d+(?:\.\d+)?)\s*/\s*10")
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)

AGENT_PATHS = (
    "ai-orchestrator/app/prompts/",
    "ai-orchestrator/app/graphs/",
    "ai-orchestrator/app/llm/",
    "ai-orchestrator/app/guardrails/",
    "ai-orchestrator/app/tools/",
    "evaluation/scenarios/",
)
DOC_SUFFIXES = (".md",)
TEST_FILE_RE = re.compile(r"(^|/)(test_[^/]+\.py|[^/]+_test\.go)$")


def sections(body: str) -> dict[str, str]:
    """Map '## Heading' -> text under it, with HTML comments removed."""
    clean = COMMENT_RE.sub("", body)
    out: dict[str, str] = {}
    for part in re.split(r"^##\s+", clean, flags=re.MULTILINE)[1:]:
        heading, _, text = part.partition("\n")
        out[heading.strip().lower()] = text.strip()
    return out


def _is_doc(path: str) -> bool:
    return path.endswith(DOC_SUFFIXES) or path.startswith("docs/") or path == "LICENSE"


def check(body: str, files: list[dict], labels: list[str]) -> list[str]:
    """Return a list of human-readable problems; empty means the description passes."""
    errors: list[str] = []
    sec = sections(body or "")
    paths = [f["filename"] for f in files]
    boxes = {
        m.group(2): (m.group(1).lower() == "x", m.group(3)) for m in BOX_RE.finditer(COMMENT_RE.sub("", body or ""))
    }

    if not REQUIREMENT_RE.search(sec.get("requirement", "")):
        errors.append("Requirement: add at least one FR-xx, NFR-xx or Sxx ID from docs/requirements.md.")

    docs_only = bool(paths) and all(_is_doc(p) for p in paths)
    ci_only = bool(paths) and all(p.startswith(".github/") or _is_doc(p) for p in paths)
    evidence = sec.get("evidence", "")
    if not docs_only:
        has_media = bool(MEDIA_RE.search(evidence))
        if not has_media and not (ci_only and ACTIONS_RUN_RE.search(evidence)):
            errors.append(
                "Evidence: attach screenshots or a screen recording of the change running locally "
                "(a green Actions run link is enough for CI-only changes)."
            )

    words = len(sec.get("understanding", "").split())
    if words < MIN_UNDERSTANDING_WORDS:
        errors.append(
            f"Understanding: write at least {MIN_UNDERSTANDING_WORDS} words in your own words (found {words})."
        )

    required = list(REQUIRED_BOXES)
    if docs_only:
        required.remove("evidence")
    for box in required:
        ticked, _ = boxes.get(box, (False, ""))
        if not ticked:
            errors.append(f"Checklist: tick **{box}** (or explain in the PR why it can't be).")
    docs_ticked, docs_text = boxes.get("docs", (False, ""))
    if not docs_ticked and "n/a" not in docs_text.lower():
        errors.append('Checklist: tick **docs**, or write "N/A" on that line.')

    score = SCORE_RE.search(sec.get("self-score", ""))
    if not score or not 0 <= float(score.group(1)) <= 10:
        errors.append("Self-score: replace '?' with your score out of 10 (docs/contributing/pr-scoring.md).")

    if any(p.startswith(AGENT_PATHS) for p in paths):
        evals_text = sec.get("evals", "")
        if not boxes.get("evals", (False, ""))[0]:
            errors.append("Evals: agent behaviour changed, so run the evals 3 times and tick **evals**.")
        if not re.search(r"\d+\s*/\s*\d+", evals_text):
            errors.append("Evals: paste the runner summary with pass counts (e.g. '36/36 runs passed').")

    def is_case(path: str) -> bool:
        return path.startswith("evaluation/scenarios/") and path.endswith((".yaml", ".yml"))

    # A rename moves the old file away, so judge renames by their previous path too.
    edited_cases = [
        f.get("previous_filename") or f["filename"]
        for f in files
        if f["status"] in ("modified", "removed", "renamed")
        and (is_case(f["filename"]) or is_case(f.get("previous_filename", "")))
    ]
    if edited_cases and "eval-change-approved" not in labels:
        errors.append(
            "Rule 11: existing eval cases changed, moved or removed "
            f"({', '.join(edited_cases)}). A maintainer must review and add the label eval-change-approved."
        )

    removed_tests = [
        f.get("previous_filename") or f["filename"]
        for f in files
        if (f["status"] == "removed" and TEST_FILE_RE.search(f["filename"]))
        or (f["status"] == "renamed" and TEST_FILE_RE.search(f.get("previous_filename", "")))
    ]
    if removed_tests and "test-change-approved" not in labels:
        errors.append(
            f"Rule 11: test files deleted or renamed ({', '.join(removed_tests)}). "
            "A maintainer must review and add the label test-change-approved."
        )
    return errors


def review_score(
    labels: list[str], approved_shas: list[str], head_sha: str, author_is_owner: bool = False
) -> list[str]:
    """The maintainer's score gate (docs/contributing/pr-scoring.md): a label score/N with N >= 7,
    plus an approving review of the current head commit, so a score can't outlive new pushes.
    The repo owner can't approve their own PR on GitHub, so their own label stands alone."""
    scores = [int(m.group(1)) for lbl in labels if (m := re.fullmatch(r"score/(\d+)", lbl))]
    if not scores:
        return ["Waiting for review: a maintainer scores the PR with /krisha-review and adds a score/N label."]
    if max(scores) < MERGE_SCORE:
        return [
            f"Score {max(scores)}/10 is below {MERGE_SCORE}: see the review comment for the "
            "production-grade improvements to make."
        ]
    if not author_is_owner and head_sha not in approved_shas:
        return [
            "There are new commits since the review, or no approving review yet: a maintainer re-reviews "
            "and approves the current commit."
        ]
    return []


def _get(url: str, token: str) -> list | dict:
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def _fetch_files(repo: str, number: str, token: str) -> list[dict]:
    files: list[dict] = []
    page = 1
    while True:
        batch = _get(f"https://api.github.com/repos/{repo}/pulls/{number}/files?per_page=100&page={page}", token)
        files += [
            {"filename": f["filename"], "status": f["status"], "previous_filename": f.get("previous_filename", "")}
            for f in batch
        ]
        if len(batch) < 100:
            return files
        page += 1


def _approved_shas(repo: str, number: str, token: str) -> list[str]:
    reviews = _get(f"https://api.github.com/repos/{repo}/pulls/{number}/reviews?per_page=100", token)
    return [r["commit_id"] for r in reviews if r["state"] == "APPROVED"]


def _local_files(base: str) -> list[dict]:
    """Changed files with their real status, like the GitHub API reports them."""
    out = subprocess.run(
        ["git", "diff", "--name-status", "-M", f"{base}...HEAD"], capture_output=True, text=True, check=True
    ).stdout
    status = {"A": "added", "M": "modified", "D": "removed", "R": "renamed", "C": "added"}
    files = []
    for line in out.splitlines():
        parts = line.split("\t")
        kind = status.get(parts[0][0], "modified")
        if kind == "renamed":
            files.append({"filename": parts[2], "status": kind, "previous_filename": parts[1]})
        else:
            files.append({"filename": parts[-1], "status": kind})
    return files


def _report(title: str, errors: list[str]) -> int:
    lines = [f"### {title}", ""]
    lines += [f"- ❌ {e}" for e in errors] or ["- ✅ All checks passed."]
    text = "\n".join(lines) + "\n"
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)
    for e in errors:
        print(f"::error::{e}")
    return 1 if errors else 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser()
    ap.add_argument("--score", action="store_true", help="only run the review score gate")
    ap.add_argument("--body-file", help="local run: PR body markdown file")
    ap.add_argument("--base", default="origin/main", help="local run: compare HEAD with this ref")
    ap.add_argument("--labels", nargs="*", default=[], help="local run: PR labels")
    args = ap.parse_args()

    if args.body_file:
        with open(args.body_file, encoding="utf-8") as fh:
            body = fh.read()
        return _report("PR description checks", check(body, _local_files(args.base), args.labels))

    # CI. Untrusted text arrives through env vars, never interpolated into a shell.
    repo, number, token = os.environ["REPO"], os.environ["PR_NUMBER"], os.environ["GH_TOKEN"]
    labels = json.loads(os.environ.get("PR_LABELS", "[]"))
    if args.score:
        author_is_owner = os.environ.get("PR_AUTHOR", "") == os.environ.get("REPO_OWNER", "-")
        return _report(
            "Review score gate",
            review_score(labels, _approved_shas(repo, number, token), os.environ["HEAD_SHA"], author_is_owner),
        )
    body = os.environ.get("PR_BODY", "")
    return _report("PR description checks", check(body, _fetch_files(repo, number, token), labels))


if __name__ == "__main__":
    sys.exit(main())
