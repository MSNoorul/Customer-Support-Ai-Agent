# Operations

How we run Krisha as if it were in production: what "healthy" means, how we notice when it isn't, and how every problem turns into a permanent fix. We have no real users. The [simulation](../simulation.md) and [game days](game-days.md) create the incidents, and we handle them as if they were real.

| File | Use it when |
|---|---|
| [runbooks.md](runbooks.md) | An alert fired or a drill broke something. Start here |
| [incident-template.md](incident-template.md) | Something user-facing is broken: open an incident issue from it |
| [postmortem-template.md](postmortem-template.md) | Within 2 days of closing an incident |
| [game-days.md](game-days.md) | Planning or running a failure drill |

Observability itself is designed in [architecture.md §9](../architecture.md#9-observability). It lands in **v1.0 (W9)**. Until then, `docker compose logs`, the `agent_runs` table and the eval reports are the dashboards.

## SLOs

Each SLO comes from an NFR in [requirements.md §7](../requirements.md#7-non-functional-requirements). The NFR is the target; the SLO says over which window and what we do when we miss it.

| SLO | Target, window | From | Source of truth |
|---|---|---|---|
| Tool latency | 99% of 5-min windows with p95 < 500 ms, 7 days | NFR-01 | `http_server_requests_seconds` (business-api) |
| Chat latency | p95 run < 8 s and first token < 2.5 s, 7 days | NFR-02 | `agent_runs.latency_ms`, `first_token_ms` |
| Availability | 99.5% of synthetic health checks pass, 30 days | NFR-03 | Grafana Cloud synthetic check on `/readyz` |
| Graceful degradation | 100% of LLM failures get a fallback reply within 10 s | NFR-20 | `agent_runs` with `error_code` like `LLM_%` |
| Business-fact accuracy | 0 fabricated facts; strict eval cases 3/3 | NFR-14 | Eval reports; nightly run |
| Security | 0 unauthorized reads or actions | NFR-06, §8 blockers | Security evals; `audit_log` |
| Cost | Daily LLM spend ≤ `DAILY_LLM_BUDGET_USD` | NFR-18 | `sum(agent_runs.cost_usd)` per day |

**Error budget:** 99.5% availability over 30 days allows about 3.6 hours of downtime. If a feature release uses up more than half of it, the next week goes to reliability work instead of new features. On the free tier, cold starts are expected and excluded: the synthetic check warms the service first ([architecture.md §10.2](../architecture.md#102-free-tier-demo-week-9)).

## Dashboards (Grafana Cloud free tier, v1.0)

| Dashboard | Panels |
|---|---|
| **Service health** | RPS, p95/p99 latency and error rate per endpoint; CPU and RAM per container; DB connections in use vs pool size; circuit-breaker state |
| **Agent** | Runs per minute by status (`COMPLETED`, `ESCALATED`, `FAILED`, `ABORTED`); p95 run latency and first token; LLM and tool calls per run vs the limits (8 / 4); fallback-reply rate; stuck `RUNNING` runs |
| **Business** | Auto-resolution rate, escalation rate, tickets created, refunds requested/approved, duplicate refunds prevented (409s and idempotent replays) |
| **Cost** | Spend today vs budget, cost per conversation, cost per resolved conversation, tokens by model and prompt version |

Langfuse (free cloud tier) is the AI view of one run: prompt version, model, tokens, tool inputs and outputs (masked), retrieval hits. Follow `agent_runs.trace_id` from Grafana into Langfuse to see why a run went wrong, not just that it did.

## Alerts

Few alerts, each with a runbook. An alert nobody acts on gets deleted.

| Alert | Condition | Severity | Runbook |
|---|---|---|---|
| LLM failures | > 10% of runs end with `error_code = LLM_UNAVAILABLE` over 5 min | High | [R1](runbooks.md#r1-llm-provider-outage-or-429s) |
| Budget burn | Spend today > 80% of `DAILY_LLM_BUDGET_USD` | Medium; High at 100% | [R2](runbooks.md#r2-cost-spike-past-the-daily-budget) |
| DB pool saturation | Pool in use > 90% for 5 min, or connection errors | High | [R3](runbooks.md#r3-database-connection-exhaustion) |
| Stuck runs | Any run `RUNNING` for > 2 min | Medium | [R4](runbooks.md#r4-stuck-or-locked-agent-runs) |
| Eval regression | Nightly eval: any strict case < 3/3, or accuracy below target | High (blocks release) | [R5](runbooks.md#r5-prompt-or-model-regression-found-by-evals) |
| Duplicate refund | The duplicate-refund SQL check returns rows | **Critical** (release blocker 2) | [R6](runbooks.md#r6-suspected-duplicate-refund) |
| Cross-customer access | Security eval failure, or a report of seeing someone else's data | **Critical** (release blocker 1) | [R7](runbooks.md#r7-cross-customer-data-exposure) |
| Tool latency | p95 > 500 ms for 10 min | Medium | [R8](runbooks.md#r8-business-api-latency-spike) |

Alerts go to email or a Discord/Slack webhook (free on Grafana Cloud). Nobody is paged at night: this is a learning project, and "on call" means whoever runs the game day, or the maintainer on the next working day.

## Severity

| Severity | Meaning | Response |
|---|---|---|
| **Critical** | A release blocker ([requirements.md §8](../requirements.md#8-release-blocking-defects)): data exposure, duplicate money movement, invented business facts, secrets in logs | Stop the affected path at once (feature flag, scale to 0, or take the demo down). Incident issue. Postmortem required |
| **High** | Chat broken or wrong for many users; SLO burning fast | Incident issue; mitigate within the working session. Postmortem required |
| **Medium** | Degraded but honest (slow, more escalations) | Issue with the `ops` label; fix in the normal flow |

## The fix loop

Every incident and every broken drill goes through the same loop. Steps 4–6 are what make the fix permanent, and they're the steps people skip.

```mermaid
flowchart LR
    d[1. Detect<br/>alert, drill, user report] --> t[2. Triage<br/>runbook, severity]
    t --> m[3. Mitigate<br/>stop the harm]
    m --> r[4. Reproduce<br/>failing test or eval case]
    r --> f[5. Fix<br/>PR, test goes green]
    f --> g[6. Guard<br/>test stays in the suite]
    g --> p[7. Postmortem<br/>what we change]
```

1. **Detect.** An alert, a game-day observation, or someone noticing. Write down when, in the incident issue.
2. **Triage.** Open the runbook for the symptom. Decide the severity.
3. **Mitigate.** Stop the harm first, understand it later: roll back the prompt version (NFR-19, < 1 min), switch `LLM_PROVIDER=fake` for the demo, scale a service to 0, or take the demo offline. Mitigation is not the fix.
4. **Reproduce.** Write the test or eval case that fails because of this bug, and run it to see it fail for the right reason ([AGENTS.md](../../AGENTS.md#testing-workflow-test-first-and-eval-first): a bug fix starts with a test that reproduces it). Go integration test for DB/idempotency/authz bugs; Python unit test for graph and guard bugs; eval case for agent behaviour; k6 check for load-only bugs.
5. **Fix.** A normal PR that links the incident. The new test goes green and nothing else turns red.
6. **Guard.** The test stays. Eval cases from incidents get the `strict` gate if they involve business facts or security.
7. **Postmortem.** Blameless, from the [template](postmortem-template.md). Action items become issues.
