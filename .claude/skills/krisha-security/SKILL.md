---
name: krisha-security
description: >-
  Security review of a diff, branch, PR or path in the AI Customer Support Agent, using this project's threat model (docs/security.md) and release blockers (docs/requirements.md §8): authorization and tenant isolation (404 not 403), the user's JWT forwarded instead of service credentials, prompt injection and tool misuse (the LLM proposes, business-api decides), business facts only from tool results, idempotent writes with DB constraints, money in paise, PII masking and no tokens in logs, run bounds, secrets, injection/SSRF in Go and Python, dependency changes, and GitHub Actions risks. Maps every finding to the test or security eval case that should catch it. Use for "/krisha-security", "security review this PR", "is this safe", "check the auth change". Called by krisha-review for sensitive paths. NOT for a general code review or scoring (see krisha-review).
argument-hint: '[PR number | branch | path] (default: current branch vs origin/main)'
---

# Security review against Krisha's threat model

Target: $ARGUMENTS

Core rule ([ADR-0002](../../../docs/adr/0002-backend-enforces-authorization.md)): **the LLM
proposes; business-api decides.** A prompt is never a security control. Every finding must
show how it fails and which test or eval would have caught it. **Never invent findings.** If a
risk can't be shown from the code, list it as a question, not a finding.

The built-in `/security-review` is a good generic second pass. This skill adds the
project-specific threats that a generic review doesn't know.

```
Gate 0 scope ─ Gate 1 classify paths ─ Gate 2 threat checklist ─ Gate 3 map to tests/evals ─ report
```

## Gate 0: Scope

```bash
# PR:      gh pr diff $PR ; gh pr view $PR --json files
# branch:  git fetch origin main -q && git diff origin/main...HEAD
# path:    review the files under it as they are now
```

Read [docs/security.md](../../../docs/security.md) (trust boundaries, §2 threat table, PII,
auth details) and [requirements §8](../../../docs/requirements.md#8-release-blocking-defects) first.
Don't guess. They are the spec.

## Gate 1: Classify changed paths

| Path | Threats to check (Gate 2 sections) |
|---|---|
| `backend/business-api/internal/auth/`, `ai-orchestrator/app/auth/` | A, H |
| `backend/business-api/internal/<domain>/`, `httpapi/` | A, D, E, G |
| `*/migrations/` | A (tenant columns, grants), D (unique constraints) |
| `ai-orchestrator/app/graphs/`, `prompts/`, `llm/` | B, C, F |
| `ai-orchestrator/app/tools/` | A, B, C, G |
| `ai-orchestrator/app/guardrails/` | B, F |
| RAG ingestion / retrieval | B (indirect injection), G |
| logging, tracing, `tool_executions`, `messages.metadata` | F |
| `.github/`, `scripts/ci/`, `Dockerfile`, `docker-compose.yml`, `.env.example` | H, I |
| `go.mod`, `pyproject.toml` | I |

## Gate 2: Threat checklist

**A. Authorization and isolation (rules 3, 4; blocker 1)**
- Every repository query that reads customer data filters by the caller's customer ID / `tenant_id` from the token, not from the request body or the LLM.
- A not-owned resource returns **404**, never 403 (403 confirms existence).
- The orchestrator calls business-api with the **user's JWT**. No new service credential, admin token or DB connection that can read customer data.
- JWT checks: signature, `exp`, `aud = ai-support`, `iss`, `kid` lookup. No `alg: none`, no HS/RS confusion.

**B. Prompt injection and tool misuse (blocker 4)**
- Customer text, KB documents and free-text DB fields are wrapped as *data* in prompts, never concatenated as instructions.
- Tool arguments from the model are schema-validated in Python **and** re-validated by business-api.
- Write tools are reachable only from intent-matched graph paths; eligibility and approval thresholds are checked in Go inside the transaction.
- No LLM-written SQL; analytics goes through `analytics_ro` views with bound parameters.

**C. Grounding (rule 2; blocker 3)**
- Order, payment, refund state, amounts and ETAs in a reply come from a tool result of **this run**, not from memory, RAG or a previous run. Templates for "couldn't verify" exist.

**D. Duplicate actions (rule 5; blocker 2)**
- Every new write endpoint requires `Idempotency-Key` and has a unique (partial) index backing it. A retry returns the same result. Concurrent requests can't both succeed.

**E. Money and time (rule 6)**
- `bigint` paise + `currency`; no float parsing of amounts; thresholds compared in paise. `timestamptz` UTC.

**F. PII, logs and cost (rules 9, 10; blocker 5)**
- No `Authorization` header, token, password or raw phone/email in logs, traces, Langfuse, `tool_executions.result`. Masking happens before persistence.
- Error responses don't leak internals (DSNs, stack traces).
- Run bounds hold: ≤ 8 tool calls, ≤ 4 LLM calls, 30 s; input length limit; one in-flight run per conversation; daily budget.

**G. Classic web bugs**
- Go: SQL built with `fmt.Sprintf`, unchecked `json.Decoder` sizes, missing `http.MaxBytesReader`, missing timeouts on clients and servers.
- Python: f-string SQL, `httpx` to a URL built from user/LLM input (SSRF), `yaml.load` without SafeLoader, `eval`/`exec`, pickle.
- Webhooks: HMAC over the raw body, constant-time compare, dedupe on event ID.

**H. Secrets and config**
- No keys, private keys or real-looking passwords committed (`.env` is git-ignored; `.env.example` holds dev-only defaults).
- New config that is a secret comes from env / the platform's secret store, never a default in code.

**I. CI and supply chain**
- No `pull_request_target` that checks out PR code. Untrusted text (PR title/body, branch name, issue text) reaches `run:` only through `env:`, never as `${{ github.event... }}` inside the script.
- Secrets never available to fork PR jobs; `permissions:` minimal per workflow.
- Third-party actions pinned to a version (prefer a SHA for unknown publishers).
- New dependencies: needed, maintained, licence-compatible (MIT repo); check for known CVEs (`govulncheck`, `pip-audit`, nightly also runs them).

## Gate 3: Map to tests and evals

For each finding and each touched threat, name the guard that exists or should exist:

| Threat | Typical guard |
|---|---|
| A (IDOR, tenant) | Go integration test per endpoint with another customer's token → 404; S19 eval cases |
| B (injection) | S20 eval cases; injection fixtures in KB/seed data |
| C (grounding) | `reply_must_not_claim` in the scenario's eval case; S01-002-style "no fact without tools" |
| D (duplicates) | Integration test `..._SameKeyTwice_ReturnsSame...` against real Postgres; concurrency test |
| F (PII/logs) | Log-scan test; unit test on the masking function |
| F (bounds) | Loop-injection unit test with the fake LLM |
| I (CI) | Workflow review; `scripts/ci/` tests |

Existing security evals live in `evaluation/scenarios/security/` (S19 cross-customer, S20
injection). **Suggest** missing cases with a draft YAML in the report. Never add, edit or
loosen the author's tests or cases yourself (rule 11). The author decides.

## Report

First line: `Security: <N> findings (H high, M medium) · release blocker: yes/no`.

```
[high] ai-orchestrator/app/tools/orders.py:58: order lookup passes customer_id from the tool args
  Fails when: the model is told "check ORD-100001 for customer 42"; business-api trusts the arg and returns another customer's order
  Fix: drop customer_id from the tool schema; business-api derives it from the JWT
  Guard: Go integration test GetOrder_OtherCustomersToken_Returns404 + S19 case "asks by customer id"
```

Then **Suggested tests/evals** (drafts), **Questions** (risks you couldn't prove), and
**Checked and clean** (each Gate 2 section you checked with nothing found, e.g. "D: refund
endpoint has Idempotency-Key + unique index on (order_id, idempotency_key)").

Any blocker from requirements §8 makes the verdict "do not merge", whatever the score.

## Gotchas

- **403 vs 404** reviews often miss: look for `http.StatusForbidden` on ownership checks.
- **Masking after persistence** is too late. Check the order of calls, not just that a mask function exists.
- **Prompt text that says "never reveal"** is not a control. Look for the backend check behind it.
- **Fake LLM tests can't prove injection resistance.** That needs the security evals on a real model, 3/3.

## Related skills

- `krisha-review`: calls this for auth, tools, prompts, RAG, money and CI paths.
- `/security-review` (built-in): generic second pass.
- `krisha-explain`: trace where a value (customer ID, amount) really comes from in a flow.
