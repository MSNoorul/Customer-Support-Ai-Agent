# Game days

A game day is a planned failure: we break the stack on purpose, watch what happens, and check it against what the design promises. It is the safest way to practise incidents, and it finds the bugs that only appear when things fail.

## How a game day runs (about 90 minutes)

| Role | Who | Does |
|---|---|---|
| **Facilitator** | One person | Picks the drill, injects the fault, keeps time. Doesn't help debug |
| **Responders** | Everyone else | Notice the problem from dashboards and alerts only, open an [incident](incident-template.md), follow the [runbook](runbooks.md) |
| **Scribe** | One responder | Keeps the incident timeline |

1. **Before (10 min).** Stack up in the `sim` profile, traffic running ([simulation.md](../simulation.md)). Write down the hypothesis: "When X fails, Krisha will Y within Z seconds (NFR-nn)."
2. **Inject (5 min).** The facilitator injects the fault without telling responders which one.
3. **Respond (30–45 min).** Detect → triage → mitigate, as in the [fix loop](README.md#the-fix-loop).
4. **Restore and check (10 min).** Remove the fault. Run the correctness checks from [load-testing.md §5](../load-testing.md#5-correctness-checks-after-every-run): no stuck runs, no duplicate refunds, no lost messages.
5. **Debrief (20 min).** Was the hypothesis right? Did the alert fire? Did the runbook work? Every gap becomes an issue. If a real bug was found, it gets a [postmortem](postmortem-template.md) and a reproducing test.

Run game days locally or on the optional VM, never on the free-tier demo.

## Drill catalogue

| # | Drill | Inject | Hypothesis | Proves | Runbook | Available from |
|---|---|---|---|---|---|---|
| G1 | Database restart | `docker compose restart postgres` during traffic | Chat returns `503` while down; after restart no lost messages and no run stuck > 45 s | NFR-10, NFR-12 | R4 | Now |
| G2 | Orchestrator crash mid-run | `docker compose kill ai-orchestrator` while runs are in flight | The next message on that conversation is accepted after the 45 s stale lock | NFR-12, ADR-0009 | R4 | Now |
| G3 | Message burst | 10 messages in 1 s on one conversation | Exactly one run; the rest get `409` | NFR-12 | R4 | Now (script), v1.0 (k6) |
| G4 | LLM outage | Fake LLM `unavailable` at 100% | Fallback + handoff within 10 s; nothing reported as done; alert fires | NFR-20 | R1 | v1.1 |
| G5 | LLM rate limiting | Fake LLM `rate_limit` at 30% | Mixed fallbacks; no client retries amplify the load | NFR-20 | R1 | v1.1 |
| G6 | Slow business-api | Toxiproxy +2.5 s latency | Tool timeouts at 3 s, honest "couldn't verify", circuit opens | NFR-08, FR-17 | R8 | v1.1 |
| G7 | Duplicate and out-of-order webhooks | Event simulator at 30% duplicates | One state transition per provider event | NFR-09, S09 | R6 | v0.5 |
| G8 | Refund race | Two refund requests for one order at the same instant, different keys | One `201`, one `409`; one refund row | NFR-09, S16 | R6 | v0.5 |
| G9 | Redis down | `docker compose kill redis` | Rate limiting fails closed; chat history and locks unaffected | §8 failure table | R3 | v0.3 |
| G10 | Kafka down | `docker compose stop kafka` for 5 min | Outbox grows, then drains; no event lost | ADR-0005 | — | v0.5 |
| G11 | Cost runaway | Simulator in realism mode, budget set to $0.05 | Budget alert at 80%; LLM calls stop at 100% with a fallback | NFR-18 | R2 | v1.0 |
| G12 | Attacker persona | Traffic simulator 100% S19/S20 personas | Zero cross-customer reads; refusals only | NFR-06, FR-10 | R7 | v1.1 |
| G13 | Bad prompt release | Activate a deliberately broken prompt version | Evals catch it; rollback in < 1 min | NFR-19 | R5 | v1.0 |

G1–G3 can be run by hand today and are a good first exercise for new contributors.

## Calendar

One game day per milestone, plus a full round at v1.1. Dates follow the [roadmap](../roadmap.md); move them with the milestones, don't skip them.

| When | Drills | Goal |
|---|---|---|
| After v0.3 (W4) | G1, G2, G3, G9 | First practice with the runbooks; run locks and history survive restarts |
| After v0.5 (W6) | G7, G8, G10 | Money paths: idempotency and the outbox under failure |
| After v1.0 (W9) | G11, G13, plus G1 on the observability stack | Alerts actually fire; dashboards answer the runbook questions |
| v1.1 (W10) | G4, G5, G6, G12, then all of G1–G13 in one session | Full production simulation; results go into the demo write-up |
| Monthly after v1.1 | Two random drills | Keep runbooks current |

Record each game day as a short note in `docs/operations/game-days/YYYY-MM-DD.md`: drills run, hypotheses held or broken, issues opened.
