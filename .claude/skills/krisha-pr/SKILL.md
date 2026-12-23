---
name: krisha-pr
description: >-
  Open a pull request for the AI Customer Support Agent the way reviewers expect: preflight the branch, run scripts/verify.sh and read its report, collect eval results when agent behaviour changed, gather screenshots or a recording, run a short understanding quiz the contributor answers in their own words, fill .github/pull_request_template.md (ticking a box only on observed evidence), check it locally with scripts/ci/check_pr.py, and create the PR as a draft. Use for "open a PR", "ship this", "create the pull request", "fill the PR template". NOT for reviewing someone else's PR (see krisha-review), and NOT for building the change (see krisha-new-task / krisha-bug-fix).
argument-hint: '[issue number] [--ready if media is already attached]'
---

# Open a PR the reviewers can trust

Target: $ARGUMENTS

The PR description is checked by CI (`pr-checks.yml` → `scripts/ci/check_pr.py`) and scored
by a human with [docs/contributing/pr-scoring.md](../../../docs/contributing/pr-scoring.md).
This skill gets the description right the first time. Its one hard rule:

> **Tick a box only when you have observed the evidence in this session.** A box you can't
> prove stays unticked, and the report says who has to tick it. The Understanding answers
> and the self-score are the contributor's words, pasted verbatim. Never write them.

```
Gate 0 preflight ─ Gate 1 verify ─ Gate 2 evals? ─ Gate 3 evidence ─ Gate 4 understanding + self-score
   ─ Gate 5 fill + local check ─ Gate 6 create draft ─ report
```

Ask the user questions as plain numbered text with lettered options and a recommendation,
e.g. `1. Run --full? A) yes (recommended: migrations changed) B) no`. Wait for the answer.

## Gate 0: Preflight (stop on any failure)

```bash
git branch --show-current          # must not be main
git status --porcelain             # must be empty: commit or stash first
git fetch origin main -q
git log --oneline origin/main..HEAD   # the commits this PR will carry
git diff --name-only origin/main...HEAD
```

- On `main`: stop. Offer to create `<type>/<kebab-summary>` from the current commits.
- Dirty tree: list the files and ask whether to commit them (with a Conventional Commit
  message) or stash. Don't decide alone.
- Issue: take it from `$ARGUMENTS`, the branch name, or commit messages. None found: ask for
  the issue number. A PR without an issue is allowed only if the user says so (write "No issue: <reason>" in What and why).
- Requirement ID: read the issue (`gh issue view <n>`) and find the FR-xx / NFR-xx / Sxx.
  CI rejects a PR without one. If the issue has none, ask the contributor which requirement in
  `docs/requirements.md` this serves.

## Gate 1: Verify

Choose the mode from the changed paths:

| Changed | Run |
|---|---|
| `*/migrations/`, `backend/business-api/internal/auth/`, `docker-compose.yml`, repository/DB code, `ai-orchestrator/app/conversations/`, `app/runs/` | `scripts/verify.sh --full` (integration tests + stack smoke) |
| anything else | `scripts/verify.sh` |

Run it, then read `.verify-report.md`. Accept it only if the report's sha equals
`git rev-parse HEAD` and every step is PASS or an explained SKIP. A FAIL stops here: show the
failing step and its output, and offer to fix it. If verify can't run (Docker down, venv
missing), say so and point at `/krisha-onboard`; leave **verify** unticked.

## Gate 2: Evals (only when agent behaviour changed)

Agent paths are the same as `AGENT_PATHS` in `scripts/ci/check_pr.py`:
`ai-orchestrator/app/{prompts,graphs,llm,guardrails,tools}/` and `evaluation/scenarios/`.

If any changed: the evals must have run **3 times** (`--runs 3`, the default) on the real model.
Contributors use their own free Gemini key (`LLM_PROVIDER=gemini` in `.env`).

1. Ask whether they already ran them. If yes, ask them to paste the runner summary. If no, offer
   to run them: `docker compose --profile dev run --rm seed-dev` once, then
   `cd evaluation && .venv/Scripts/python -m runner --filter <ids>` (on Linux/macOS: `.venv/bin/`). Pace runs, because the free tier
   returns 429 on bursts.
2. Paste the summary (model, cases, pass counts like `36/36`) into `## Evals`.
3. A security case (`evaluation/scenarios/security/`) below 3/3 is a release blocker. Stop and
   say so. Don't open the PR as if it were fine.
4. An **existing** eval case modified or removed: warn that CI needs the maintainer label
   `eval-change-approved` (AGENTS.md rule 11). Ask the contributor to explain why in What and why.
   Same for a deleted test file (`test-change-approved`).

No agent paths changed: write `N/A` under `## Evals` and leave **evals** unticked (CI allows it).

## Gate 3: Evidence

CI needs a screenshot or recording unless the PR is docs-only (a green Actions run link is
enough for CI-only changes).

1. Ask:
   `1. Evidence? A) I have files: <paths> B) I'll drag them into the PR after it's created (recommended: gh can't upload images) C) docs/CI-only, no media`
2. `gh` cannot upload images, so the PR is created as a **draft** in every case except `--ready`
   with media already referenced by URL. Under `## Evidence` write what each file will show
   (e.g. "1. Krisha replying to S04 delay with the order ref") so the contributor knows what to attach.
3. Remind them: no real tokens, passwords, emails or phone numbers in a screenshot. Crop the
   devtools `Authorization` header.

Tick **evidence** only if a media URL is already in the body. Otherwise leave it unticked and
put it on the "left for you" list.

## Gate 4: Understanding + self-score (the contributor's words)

Hand off to **krisha-learn** in `quiz` mode on this branch with the three template questions:

1. How does the change work, end to end?
2. What could break in production, and what protects against it?
3. Which AGENTS.md rules or design decisions did this touch, and why does it follow them?

krisha-learn gives feedback and hints, but what goes into `## Understanding` is the
contributor's **final answers, verbatim**. They may improve an answer after feedback, and it's still their text.
Fewer than 60 words in total fails CI. Say so and let them add more. If they decline the quiz,
leave the section for them to write and leave **understanding** unticked.

Then ask for the self-score: show the five dimensions from `pr-scoring.md` (0–2 each) and ask
them to score each. Write `Self-score: N/10` with their total. Don't suggest a number
first.

Also ask: "Which AI tools did you use, and for what?" Paste their answer under `## AI usage`.

## Gate 5: Fill the template and check it locally

Copy `.github/pull_request_template.md` to the scratchpad as `pr-body.md` and fill it in. Keep the
headings and the `**bold ids**` exactly as they are, because CI parses them.

| Box | Tick only when |
|---|---|
| **requirement** | An FR/NFR/Sxx ID is under `## Requirement` |
| **tests-first** | You saw the new test or eval fail before the change in this session, or the contributor pasted the failing output. Quote it in How I tested it |
| **verify** | `.verify-report.md` is for this HEAD sha and all steps PASS or have an explained SKIP |
| **manual-test** | The contributor described the steps they performed on the local stack (identity, message, what they saw). Ask them for these steps |
| **evidence** | A media URL is in the body, or the PR is docs-only |
| **understanding** | The contributor's own answers are in `## Understanding` |
| **evals** | Gate 2 summary pasted, 3 runs each. Leave unticked when N/A |
| **docs** | Docs/ADR updated in the diff, or write `N/A` on the line when nothing needed |
| **no-secrets** | You grepped the diff for keys, tokens and emails (`git diff origin/main...HEAD \| grep -nEi 'api[_-]?key\|secret\|token\|password\|@[a-z0-9.-]+\.[a-z]{2,}'`) and checked hits are fixtures or placeholders, and the contributor confirms the screenshots are clean |

Run the CI check locally before creating the PR:

```bash
python scripts/ci/check_pr.py --body-file "<scratchpad>/pr-body.md"   # diffs HEAD against origin/main (--base to change)
```

Expected failures at this point are only the boxes that are legitimately waiting for the
human (usually **evidence**). Fix any other failure before continuing.

## Gate 6: Create the draft PR

Title: Conventional Commit, `type(scope): summary (#issue)`, where type is one of
`feat fix docs test refactor perf ci chore`. Scope is the area: `business-api`, `orchestrator`,
`evals`, `auth`, `rag`, `graph`, `ci`, `docs`.

```bash
git push -u origin HEAD
gh pr create --draft --title "<title>" --body-file "<scratchpad>/pr-body.md"
```

Body must contain `Closes #<issue>` in What and why so the issue closes on merge.

## Report (one screen)

First line: `Draft PR #N created: <url>` or `Blocked: <reason>`.

| Box | State | Evidence or who ticks it |
|---|---|---|
| verify | ✅ | `.verify-report.md` @ abc1234, 6 PASS |
| evidence | ⬜ | You: drag the 2 screenshots into Evidence, then tick it |
| … | | |

Then: "When the boxes are ticked, mark the PR **Ready for review**. pr-checks re-runs on edit.
The maintainer scores it with /krisha-review. 7/10 or more merges."

## Gotchas

- **Stale verify report.** A commit after verify changes the sha. Re-run, don't reuse.
- **Template headings edited.** CI finds sections by `## Heading` and boxes by `**id**`. A renamed
  heading reads as an empty section.
- **Text inside `<!-- -->` doesn't count.** CI strips comments, so put answers outside them.
- **Windows venv paths** are `.venv/Scripts/`, Linux/macOS `.venv/bin/`. Quote paths: user
  folders can contain spaces.
- **Draft PRs.** Reviewers ignore drafts. The contributor must mark it ready.
- **Evals on the free tier** flake with 429/503. A miss caused by a provider error is a re-run,
  not a pass. Say which it was.

## Related skills

- `krisha-learn`: the understanding quiz (Gate 4).
- `krisha-walkthrough`: run it before this one if the contributor wants to review the diff first.
- `krisha-review`: what the maintainer runs on the other side.
- `krisha-onboard`: when verify can't run because the setup is broken.
