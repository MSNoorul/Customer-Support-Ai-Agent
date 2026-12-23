# Incident: <short description of the symptom>

Copy this into a GitHub issue with the `incident` label. Keep it updated while you work; it becomes the postmortem's timeline. All times in UTC.

| Field | Value |
|---|---|
| Severity | Critical / High / Medium ([definitions](README.md#severity)) |
| Status | Investigating → Mitigated → Resolved |
| Detected | YYYY-MM-DD HH:MM by (alert name / drill / person) |
| Environment | local / sim profile / free-tier demo / VM |
| Commit / image | `git rev-parse --short HEAD` |
| Runbook | [R?](runbooks.md) |
| Release blocker? | Yes (which one, [requirements.md §8](../requirements.md#8-release-blocking-defects)) / No |

## Impact

Who or what is affected, and how badly. For example: "30% of chats get the fallback reply; nothing wrong was told to customers." Say explicitly whether any customer was told something false, or saw someone else's data.

## Timeline

| Time (UTC) | What happened / what we did |
|---|---|
| HH:MM | Alert fired: … |
| HH:MM | Started runbook R? |
| HH:MM | Mitigation: … |
| HH:MM | Confirmed mitigated: metric back to … |

## Evidence

Links, not pastes. Never paste tokens, passwords or unmasked phone numbers or emails ([AGENTS.md rule 9](../../AGENTS.md#non-negotiable-rules)).

- Grafana panel / query:
- Langfuse trace or `agent_runs.trace_id`:
- Log lines (masked):

## Mitigation

What stopped the harm, and how it gets undone later (e.g. "prompt `compose_reply` rolled back v6 → v5").

## Follow-ups

- [ ] Reproducing test or eval case: PR #
- [ ] Fix: PR #
- [ ] Postmortem (Critical/High): link
