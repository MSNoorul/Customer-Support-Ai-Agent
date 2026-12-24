---
name: krisha-bug-fix
description: >-
  Fix a reported bug in the AI Customer Support Agent the project's way: confirm the bug from its GitHub issue, eval failure or incident; reproduce it FIRST as a failing test or eval case; find the root cause with path:line (or label it a hypothesis); get the plan approved (with krisha-system-design when auth, money, prompts or schema are involved); fix the minimum; keep the reproduction as a regression; verify; write the postmortem note when it came from an incident; then hand off to krisha-pr. Use for "/krisha-bug-fix", "fix issue #34", "this eval keeps failing", "the agent said a refund was approved when it wasn't", "fix what the runbook found". NOT for new features (see krisha-new-task), and NOT for security reviews of a diff (see krisha-security).
argument-hint: '[issue number | eval case id (e.g. S19-001) | short description of the bug]'
---

# Fix a bug

Target: $ARGUMENTS

A bug fix starts with a test that reproduces the bug ([AGENTS.md](../../../AGENTS.md)).
The reproduction is the proof that the bug existed and the proof that the fix
works, and it stays in the suite so the bug can't come back.

```
Gate 0  confirm      issue / eval / incident → one bug, in scope      → user confirms
Gate 1  reproduce    failing test or eval, failing for THIS reason    → show the red output
Gate 2  root cause   path:line, or "hypothesis: …"                    → report
Gate 3  plan         fix + regression + risks (design if sensitive)   → approval in words
Gate 4  fix          minimum change → green → verify → evals 3×
Gate 5  close out    postmortem note (incidents) → krisha-walkthrough → krisha-pr
```

Questions go as plain numbered text with lettered options and a
recommendation. Collect all of a gate's questions into one message.

## Gate 0: confirm the bug

Sources:

| Source | How to read it |
|---|---|
| GitHub issue labelled `bug` | `gh issue list --label bug --state open`, then `gh issue view <n> --comments` |
| An eval failure | The case YAML in `evaluation/scenarios/**`, plus the runner report in `evaluation/reports/` |
| A runbook or incident | `docs/operations/runbooks.md` (R1–R8) and the incident doc, if one exists |

Show the bug as reported, word for word: expected, actual, steps, identity,
seed. Then restate it in one sentence and ask:
`1. Is this the bug? A) yes, reproduce it (recommended) B) it's a different one C) it's not a bug (expected behaviour per docs/agent-spec.md)`.

Check that one issue exists. If the bug came from an eval or incident, offer
to create one (`gh issue create --label bug`, body: Expected, Actual, Steps,
Requirement IDs, Source) and create it only after approval. Then make the
worktree, `scripts/worktree.sh fix/<issue#>-<kebab>`, and work only inside it
(krisha-new-task Gate 2 has the details, including the shared Docker stack).

**Release blockers first.** If the bug is one of the defects in
`docs/requirements.md` §8 (cross-customer read, duplicate refund, a fact not
from a tool result, an unapproved refund over threshold, secrets or PII in
logs), say so on the first line. A suspected data exposure is a security report:
follow `SECURITY.md` and don't describe the exploit in a public issue.

## Gate 1: reproduce first

Pick where the reproduction lives:

| Kind of bug | Reproduction |
|---|---|
| Business rule, eligibility, state transition, idempotency, authz | Go test. Use an integration test (`-tags integration`, real Postgres) when constraints or transactions are involved |
| Orchestrator node, guard, tool wrapper, parsing | Python unit test with the fake LLM and fake HTTP |
| What Krisha **said**: a wrong fact, a leak, a missed escalation, injection | Eval case in `evaluation/scenarios/<area>/Sxx-NNN-<kebab>.yaml`. Security and business-fact cases must pass **3/3** |
| Several of the above | The lowest layer that shows it, plus an eval case if the reply was wrong |

Name tests by behaviour, e.g.
`TestCreateRefund_SameKeyTwice_ReturnsSameRefund` or
`test_reply_without_tool_result_does_not_state_status`.

Run it and **show the red output**. It must fail *because of the bug*, not
because of a compile error, a missing seed or a typo. If the bug won't
reproduce, stop and report what you tried. Don't fix a bug you couldn't make fail.

## Gate 2: root cause

- Trace from the symptom to the line that causes it. Cite `path:line` for
  each step. Use `/krisha-explain` for the flow if it crosses services.
- Mark each claim as **observed** (seen in a run or log), **code-read**, or
  **hypothesis**. A root cause you haven't proven is a hypothesis.
- Ask why it wasn't caught: a missing test, a missing eval case, a rule
  enforced only in a prompt (rule 1), or a missing constraint (rule 5). The
  answer shapes the regression.

## Gate 3: plan and approval

Show the plan in one message:

1. The fix: files and functions, and why this is the minimum.
2. The regression: the Gate 1 reproduction, plus any neighbour cases (another
   owner, a duplicate key, a timeout).
3. Risks: what else uses this code (grep every caller).
4. Design: run `/krisha-system-design` first if the fix touches auth, tools,
   prompts, graphs, RAG, money or refunds, migrations, or the contract.

Then ask: `1. A) approve the plan (recommended) B) revise`. No fix before
approval in words.

## Gate 4: fix

1. Make the minimum change. Contract first for API changes
   (`contracts/business-api.openapi.yaml` → `go generate ./internal/api`).
   Migrations are forward-only and new: never edit an applied migration.
2. Re-run the reproduction and **show it green**.
3. Run `scripts/verify.sh`. Add `--full` if the DB, auth, compose or
   Dockerfiles changed. A SKIP is not a PASS.
4. Evals: if agent paths changed or the reproduction is an eval case, run the
   affected cases 3× on a real LLM (`python -m runner --filter <id>`), paced
   for the free tier. Keep the summary for the PR.

**Never weaken a test to make it pass** (rule 11). If an existing test or
eval looks wrong, stop. Explain why, with the requirement ID, and let the
maintainer decide. CI blocks an edited eval case without the
`eval-change-approved` label.

## Gate 5: close out

- **From an incident**: fill `docs/operations/postmortem-template.md`
  (blameless: timeline, root cause, why it wasn't caught, the regression test,
  follow-ups) and link it in the PR. Update the runbook if a step was missing or wrong.
- `/krisha-walkthrough` so the contributor can explain the fix.
- Hand off: `/krisha-pr`, stage Raise. It runs the reviews (`/simplify`, architecture,
  security) that fit the size of the fix. The PR body links `Closes #<issue>`, the requirement
  ID, the red-then-green output and the eval summary.

## Handoff report

First line: `done`, `blocked: <reason>`, or `needs-decision: <question>`.

| Claim | Verified or assumed | Evidence |
|---|---|---|
| Bug confirmed (issue #n) | | link |
| Reproduced, failing for the bug's reason | | the red line |
| Root cause | observed / code-read / hypothesis | `path:line` |
| Plan approved | | the user's words |
| Reproduction now green | | test output |
| verify.sh | | `.verify-report.md` |
| Evals 3× (if agent changed) | | runner summary |
| Postmortem (if incident) | | path |

## Gotchas

- **Flaky ≠ fixed.** An eval that passes 2/3 still fails. LLM variance is
  real; security and business-fact cases need 3/3.
- **Gemini 503/429** in a run is a provider error, not the bug. Re-run paced
  before concluding anything.
- **404 vs 403.** "Fixing" a not-found into a forbidden leaks existence (rule 4).
- **Fixing in the prompt.** If the fix is "tell the model not to", the real
  fix probably belongs in business-api or a guard (rule 1). A prompt tweak can
  be added on top, but it doesn't replace the enforcement in code.
- **Stale stack.** Rebuild (`docker compose up -d --build`) before trusting a
  reproduction on the stack.

## Related

krisha-new-task (features) · krisha-explain · krisha-system-design ·
krisha-security · krisha-walkthrough · krisha-pr · krisha-learn
