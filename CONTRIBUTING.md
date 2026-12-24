# Contributing

Welcome! This is a learning project: an AI customer-support agent (Krisha) for a simulated food-delivery platform, built the way a production team would build it. Read the [README](README.md) first for what it is and the [roadmap](docs/roadmap.md) for where it's going.

**What we optimise for:** understanding and system design, not lines of code. Use AI tools as much as you like. But every PR has to show that *you* understand what you built, that you ran it yourself, and that it is production grade. The process below is built around that.

## Contents

1. [Set up](#1-set-up)
2. [Pick something to work on](#2-pick-something-to-work-on)
3. [The workflow](#3-the-workflow)
4. [Verify locally before a PR](#4-verify-locally-before-a-pr)
5. [Open the PR](#5-open-the-pr)
6. [Review and scoring](#6-review-and-scoring)
7. [Claude Code skills and hooks](#7-claude-code-skills-and-hooks)
8. [LLM keys, evals and cost](#8-llm-keys-evals-and-cost)
9. [Learning mode](#9-learning-mode)
10. [Not using Claude Code?](#10-not-using-claude-code)

## Ground rules

- [AGENTS.md](AGENTS.md) holds the 11 non-negotiable rules (the LLM proposes and business-api decides; facts come only from tool results; 404 not 403; idempotent writes; money in paise; …). Read them before your first PR. CI and review enforce them.
- **Test first, eval first** ([ADR-0007](docs/adr/0007-test-first-and-eval-first-development.md)). Every change starts with a test or eval case that fails for the expected reason.
- **Never weaken a test to make it pass** (rule 11). If a test looks wrong, say so in the PR. A maintainer decides.
- Be kind. [Code of conduct](CODE_OF_CONDUCT.md). Security bugs go privately through [SECURITY.md](SECURITY.md), never to a public issue.

## 1. Set up

With Claude Code: open the repo and run **`/krisha-onboard`**. It checks your machine and walks you to a first chat with Krisha.

By hand:

| Need | Version |
|---|---|
| Docker Desktop | about 4 GB of memory for Docker |
| Go | 1.25+ (it downloads the pinned 1.26 toolchain automatically) |
| Python | 3.12+ |
| GitHub CLI (`gh`) | logged in |
| pre-commit | `pip install pre-commit` |

```bash
git clone https://github.com/MSNoorul/Customer-Support-Ai-Agent.git && cd Customer-Support-Ai-Agent
cp .env.example .env                          # fake LLM by default: no key, no cost
pre-commit install                            # runs the CI rules on every commit
docker compose up -d --build --wait           # Postgres, Redis, migrations, both services
docker compose --profile dev run --rm seed-dev

# Python venvs for tests (use .venv/bin on Linux/macOS)
(cd ai-orchestrator && python -m venv .venv && .venv/Scripts/pip install -e ".[dev]")
(cd evaluation && python -m venv .venv && .venv/Scripts/pip install -e ".[dev]")

scripts/verify.sh                             # should print "verify: PASS"
```

Then send Krisha a message (README → *Chat with Krisha*). On Windows the orchestrator runs in Docker, because psycopg async doesn't work on the default event loop.

**Reading order for your first day:** [README](README.md) → [AGENTS.md](AGENTS.md) → [requirements](docs/requirements.md) → [architecture](docs/architecture.md) → [agent spec](docs/agent-spec.md) → [roadmap](docs/roadmap.md). Then run `/krisha-explain` on the delayed-order flow (S04) to see one request end to end.

## 2. Pick something to work on

- Start with an issue labelled [`good first issue`](https://github.com/MSNoorul/Customer-Support-Ai-Agent/labels/good%20first%20issue). Comment "I'll take this" so two people don't build the same thing.
- Bigger work comes from the **feature cards** in [docs/roadmap.md](docs/roadmap.md). Each card lists the requirement IDs, the concept you'll learn, and the tests to write first. Issues are labelled by version (`v0.2`, `v0.3`, …).
- We add advanced features **one at a time**: a version starts only when the previous version's evals are green.
- Have an idea that isn't on the roadmap? Open a Discussion first.

## 3. The workflow

```mermaid
flowchart LR
    A[Issue with<br/>FR/NFR/Sxx] --> B[Worktree]
    B --> C{Non-trivial?}
    C -- yes --> D[Design approved<br/>/krisha-system-design]
    C -- no --> E
    D --> E[Failing test<br/>or eval first]
    E --> F[Implement<br/>the minimum]
    F --> G[scripts/verify.sh<br/>+ evals 3×]
    G --> H[Self-review<br/>+ /simplify if large]
    H --> I[Draft PR<br/>/krisha-pr]
    I --> J[Review + score<br/>≥ 7 merges]
    J -- changes requested --> F
```

`/krisha-pr` runs this whole loop with you, stopping for your approval at each gate. Start with `/krisha-pr "what you want to build"`, and come back with `/krisha-pr <PR#>` when your review arrives.

**Worktrees:** each task gets its own folder, so your main folder stays on `main`. `scripts/worktree.sh <type>/<issue#>-<short-name>` creates it, makes the branch, copies your `.env` and builds the venvs. All worktrees share one Docker stack and database, so run the stack from one at a time. After the merge: `git worktree remove .claude/worktrees/<name>`.

**Branches:** `<type>/<issue#>-<short-name>`, e.g. `feat/12-order-status-tool`, `fix/34-refund-double-submit`.
**Commits and PR titles:** [Conventional Commits](https://www.conventionalcommits.org/) `type(scope): summary (#issue)`.

| Types | Scopes |
|---|---|
| `feat` `fix` `docs` `test` `refactor` `chore` `ci` | `business-api` `orchestrator` `evals` `contracts` `db` `docs` `ci` `infra` `frontend` |

PRs are squash-merged, so the PR title becomes the commit on `main`.

**Design first** for anything that touches auth, money, prompts, graphs, tools, schema or a public API. Use `/krisha-system-design` and get the design approved in the issue before writing code. Decisions with trade-offs become an ADR in `docs/adr/`.

## 4. Verify locally before a PR

`scripts/verify.sh` runs the same checks as CI in about a minute. It writes `.verify-report.md`, which `/krisha-pr` reads.

| You changed | Run | Why |
|---|---|---|
| Anything | `scripts/verify.sh` | Format, lint, unit tests, contract sync, migration rules, eval files |
| Migrations, repositories, auth, idempotency, `docker-compose.yml` | `scripts/verify.sh --full` | Real-Postgres integration tests and a stack boot. We never mock SQL |
| Prompts, graphs, LLM, guardrails, tools, eval cases | Evals, 3 runs per case (see §8) | Agent behaviour only shows up against a real model |
| Anything a user can see or call | **Manual test on the local stack**, with screenshots or a recording | Required evidence for the PR |

## 5. Open the PR

Run **`/krisha-pr`** in your worktree. It reviews the change first. A **large** one (over 400 changed lines, over 10 files, more than one service, or any auth, money, prompt or migration path; `python scripts/ci/pr_size.py` tells you) also gets `/simplify` and an architecture review. Then it runs verify, asks for your evidence, quizzes you on the change (you answer in your own words) and fills in the [PR template](.github/pull_request_template.md). It ticks a checkbox only when it has seen the evidence for it. It opens the PR as a **draft**. Drag your screenshots or recording into the description, then mark it ready.

Every PR needs:

| Section | What we look for |
|---|---|
| **Requirement** | At least one FR-xx / NFR-xx / Sxx |
| **How I tested it** | Commands and manual steps someone else can repeat |
| **Evidence** | Screenshots or a screen recording of it working locally (docs-only PRs are exempt) |
| **Evals** | Runner summary with pass counts, if agent behaviour changed |
| **Understanding** | In *your own words*: how it works, what could break in production, which rules apply (60+ words) |
| **AI usage** | Which tools you used for what. Fine to use. It tells reviewers what to probe |
| **Self-score** | Your score out of 10 from the [rubric](docs/contributing/pr-scoring.md) |
| **Checklist** | Each box ticked honestly |

The `pr-checks` workflow reads the description and fails, with a clear message, when something is missing. Editing the description re-runs it in seconds. What every CI check does and how to fix it: [docs/contributing/ci.md](docs/contributing/ci.md).

## 6. Review and scoring

A maintainer reviews with `/krisha-review` and scores the PR on five dimensions: value, correctness and tests, production readiness, design, and evidence and understanding. **7/10 or more is eligible to merge.** Below 7, the review names the 1–3 changes that would make it production grade. The full rubric is in [docs/contributing/pr-scoring.md](docs/contributing/pr-scoring.md), and the review process is in [docs/contributing/reviewing-prs.md](docs/contributing/reviewing-prs.md).

Expect questions about your change in the review. Answering them is part of the learning.

## 7. Claude Code skills and hooks

The repo ships project skills in `.claude/skills/`. Type the name in Claude Code:

| Skill | Use it to |
|---|---|
| `/krisha-pr` | **Start here.** Issue → worktree → design → build → review → draft PR, then work through the review |
| `/krisha-onboard` | Set up your machine and get to a first chat |
| `/krisha-new-task` | Take a feature from issue to PR-ready worktree (`/krisha-pr` calls this) |
| `/krisha-bug-fix` | Reproduce a bug as a failing test first, then fix it |
| `/krisha-system-design` | Design a backend/agent change and get it approved before code |
| `/krisha-ui-design` | Mock up a screen (customer chat, ops dashboard) before building it, using the colours in `frontend/palette.css` |
| `/krisha-explain` | Step through one flow like a debugger (graph, LLM calls, tools, DB) |
| `/krisha-walkthrough` | Explain what a branch changed, before you open the PR |
| `/krisha-learn` | Learning mode: explain, quiz, or guide you through designing it yourself |
| `/krisha-review` | Maintainers: review and score a PR. Contributors: `--self` before opening one |
| `/krisha-security` | Security review against our threat model and release blockers |

The built-in `/code-review`, `/security-review` and `/simplify` work too.

**Hooks** (`.claude/settings.json`) run automatically in Claude Code sessions:

- They block edits to `.env`, generated code (`*.gen.go`) and applied migrations.
- They ask before an existing eval case is changed.
- They format each file after an edit.

**pre-commit** enforces the same rules on every commit, whatever editor you use. CI enforces them for everyone, so it is the final word.

## 8. LLM keys, evals and cost

- The default `LLM_PROVIDER=fake` needs no key and costs nothing. All unit tests use it.
- For real replies and evals, use a **free Gemini key** (ADR-0010). Uncomment the Gemini lines in `.env`, then run `docker compose up -d`. The free tier rate-limits bursts, so run evals with a filter: `cd evaluation && .venv/Scripts/python -m runner --filter S04`.
- Each case runs 3 times. Security and business-fact cases must pass **3/3**.
- Never commit a key. `.env` is gitignored, and gitleaks runs in pre-commit and CI.
- Maintainers run the full suite nightly on `main` (`nightly.yml`) and on Claude before releases.

## 9. Learning mode

How much you learn from a PR is up to you. `/krisha-learn` is there when you want it:

- `/krisha-learn explain <topic or flow>`: the concept first, in this codebase's terms, then the code.
- `/krisha-learn quiz <PR or branch>`: Socratic questions on how it works, what breaks, and system-design what-ifs. Hints come before answers. `/krisha-pr` uses a short version for your Understanding section.
- `/krisha-learn design <feature>`: you design it, step by step, then compare with what we built.

## 10. Not using Claude Code?

That's fine. [AGENTS.md](AGENTS.md) is the instruction file for any AI coding tool (Codex, Cursor, Copilot and others read it). Follow sections 3–5 by hand: `scripts/verify.sh`, fill the PR template yourself, and `pre-commit` plus CI enforce the same rules. You can check your description before pushing:

```bash
python scripts/ci/check_pr.py --body-file my-pr.md          # compares HEAD with origin/main
```

## Getting help

Ask in GitHub Discussions, or comment on the issue. "I don't understand X yet" is a good question here.
