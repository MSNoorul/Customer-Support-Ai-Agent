---
name: krisha-onboard
description: >-
  Set up the AI Customer Support Agent for a first-time contributor on Windows, macOS or Linux, and get them to a first chat with Krisha: check prerequisites (Docker memory, Go, Python, gh, git email, pre-commit), create .env, build the venvs, start the stack, seed the eval customers, send a chat, run scripts/verify.sh, then hand over a reading order and a first issue. Use for "/krisha-onboard", "set up this project", "I'm new here", "how do I run this locally", "my stack won't start on first run". NOT for starting work on a task (see krisha-new-task) or explaining how a flow works (see krisha-explain).
argument-hint: '[optional: "check" to only verify prerequisites, or "gemini" to set up a real LLM key]'
---

# Onboard a new contributor

Target: $ARGUMENTS

Goal: from a fresh clone to (1) a running stack, (2) a chat with Krisha,
(3) a green `scripts/verify.sh`, and (4) knowing what to read and what to
pick up first. Change nothing outside the contributor's local setup. Never
commit, push, or write a real key anywhere except their own `.env`.

```
Gate 0  prerequisites   versions + Docker memory      → stop on a blocker, show the fix
Gate 1  local config    .env, venvs, pre-commit        → ask before choosing an LLM
Gate 2  stack           compose up, seed, first chat    → stop on a failing service
Gate 3  verify          scripts/verify.sh               → report PASS/FAIL/SKIP per step
Gate 4  orientation     reading order, first issue      → report
```

Questions to the user go as plain numbered text with lettered options and a
recommendation, e.g. `1. LLM: A) fake (recommended) B) Gemini free key`.

## Gate 0: prerequisites

Run each check and put the results in one table (`Tool | Found | Needed | OK`).

| Check | Command | Needed |
|---|---|---|
| Docker running | `docker info --format '{{.MemTotal}}'` | Running; ≥ 4 GB for Docker (the stack's limits fit inside ~7.4 GB) |
| Docker Compose | `docker compose version` | v2 |
| Go | `go version` | 1.25+ is enough: Go downloads the pinned toolchain (go1.26.x, see `backend/business-api/go.mod`) on first build |
| Python | `python --version` or `python3 --version` | 3.12+ |
| GitHub CLI | `gh --version`, `gh auth status` | Logged in (needed by krisha-pr and for issues) |
| git identity | `git config user.name`, `git config user.email` | Set. Suggest the GitHub noreply address if they don't want their email public: every commit in a public repo shows it |
| pre-commit (optional) | `pre-commit --version` | Recommended; `pip install pre-commit` |
| jq, uuidgen | `jq --version` | Only for the curl chat example; skip the example if missing |

Stop and show the exact install step for anything missing. Don't install
system software yourself without asking.

**Windows:** use Git Bash for the commands in this repo. The orchestrator runs
in Docker, not on the host: psycopg async doesn't work on the default Proactor
event loop. Its venv is still needed for unit tests and ruff.

## Gate 1: local config

1. `.env`: if it's missing, `cp .env.example .env`. Never overwrite an
   existing `.env`. Show a diff of the keys only (never values).
2. LLM choice. Ask:
   `1. Which LLM for local runs? A) fake: deterministic, free, no key (recommended to start) B) Gemini free key: real replies and evals ([ADR-0010](../../../docs/adr/0010-gemini-as-eval-stand-in.md))`
   For B, the contributor pastes `GEMINI_API_KEY` into `.env` themselves, and
   sets `LLM_PROVIDER=gemini` plus `gemini-` router and reply models. Don't
   echo the key back, and don't put it anywhere else. Free-tier limits are low,
   so evals must be paced ([docs/hosting.md](../../../docs/hosting.md)).
3. Python venvs, one per project:
   ```bash
   cd ai-orchestrator && python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"   # .venv/bin on macOS/Linux
   cd ../evaluation  && python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"
   ```
4. `pre-commit install` at the repo root, if they have pre-commit. The hooks
   (secrets scan, gofmt, ruff, migration guard) run the same rules as CI.

## Gate 2: stack and a first chat

```bash
docker compose up -d --build --wait
curl -fsS localhost:8090/readyz && curl -fsS localhost:8000/readyz
docker compose --profile dev run --rm seed-dev     # eval customers from evaluation/identities.yaml
```

Then the first chat from the README "Chat with Krisha" block. Log in as
`eval.basic@example.test`, create a conversation with an `Idempotency-Key`,
and stream one message. With `LLM_PROVIDER=fake` the reply is scripted; say
so, so nobody reads it as a model answer.

If a service fails: `docker compose ps`, then `docker compose logs <service>
--tail 80`. Common causes are in Gotchas. Stop at the first failing service
and report what you saw.

## Gate 3: verify

```bash
scripts/verify.sh            # fast: Go fmt/vet/test, orchestrator ruff+pytest, evals validate+pytest, scripts/ci
scripts/verify.sh --full     # adds Go integration tests (real Postgres) and the stack smoke
```

Read `.verify-report.md` and report each step as PASS, FAIL or SKIP. Report
only what you saw run ("observed"). A SKIP is not a PASS: name the reason.

## Gate 4: orientation

Reading order, each with one line on why it matters:

1. `README.md`: what the product is, and the architecture at a glance
2. `AGENTS.md`: the 11 non-negotiable rules and the test-first and eval-first workflow
3. `docs/requirements.md`: FR/NFR/Sxx IDs, the permission matrix (§6), release blockers (§8)
4. `docs/architecture.md`: §1 rules, §5 message lifecycle, §6 write actions
5. `docs/agent-spec.md`: how Krisha must behave
6. `docs/roadmap.md`: versions and feature cards; where the project is now
7. `CONTRIBUTING.md`: branches, PR checklist, scoring

Then suggest:

- `/krisha-explain "My order is 50 minutes late → reply + ticket"`, the S04 delayed-order flow, to see the whole system in one path
- `gh issue list --label "good first issue"`, then `/krisha-new-task <issue#>`
- `/krisha-learn`, if they want questions on what they just read

## Handoff report

First line: `done`, `blocked: <reason>`, or `needs-decision: <question>`.

| Claim | Verified or assumed | Evidence |
|---|---|---|
| Prerequisites met | | versions table |
| `.env` present, LLM = fake / gemini | | key names only |
| Stack ready | | readyz output |
| Seeded and first chat streamed | | first SSE event line |
| verify.sh | | `.verify-report.md` summary |

## Gotchas

- **Port clash.** The ports are deliberately non-default (55432, 56379, 8090,
  8000). If one is still taken, change it in `.env`, not in `docker-compose.yml`.
- **Docker memory.** Compose waits forever, or Postgres gets OOM-killed, when
  Docker Desktop has under ~4 GB. Raise the limit in Docker Desktop settings.
- **Stale image.** After pulling new code, rebuild with `docker compose up -d --build`.
  A "missing column" error usually means an old container.
- **`seed-dev` twice** is safe; it's idempotent. A login failure usually
  means the seed didn't run.
- **Usernames with spaces (Windows).** Quote every path in Bash.
- **Gemini 429/503.** The free tier rate-limits bursts. This is not a bug in
  the agent; pace eval runs.
- **Never commit `.env`.** It's gitignored, and the secret scan blocks it in pre-commit and CI.

## Related

krisha-new-task (start work) · krisha-explain (understand a flow) ·
krisha-learn (learning mode) · krisha-pr (open a PR)
