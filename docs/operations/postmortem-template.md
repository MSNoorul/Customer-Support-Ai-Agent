# Postmortem: <incident title>

Required for Critical and High incidents, and for any game day that found a real bug. Write it within 2 days and save it as `docs/operations/postmortems/YYYY-MM-DD-<slug>.md`.

**Blameless.** We describe what the system and the process allowed, not who made a mistake. "The prompt change shipped without the eval run" leads to a fix (a CI gate). "X forgot to run the evals" leads to nothing.

| Field | Value |
|---|---|
| Incident | #issue |
| Severity | |
| Duration | Detected → mitigated → resolved |
| Author / reviewers | |

## Summary

Three or four sentences: what broke, who was affected, how it was fixed.

## Impact

Numbers where possible: runs affected, fallback replies, wrong facts told, money moved, error-budget minutes used.

## Timeline

Copy it from the incident issue and add the key decisions.

## Root cause

Ask "why" until you reach something we can change. For example: the reply was wrong → the model saw a stale order status → the graph reused a tool result from an earlier run → the state was not reset between runs → there was no test for state isolation between runs.

## What went well / what went badly

- Detection: how long until we noticed, and could an alert have caught it sooner?
- Mitigation: did a runbook exist, and did it work?
- Did the design rules hold? (Backend decides, facts only from tools, 404 not 403, idempotency.)

## Guard

The test or eval case that now fails if this happens again. Link it. If there isn't one, the postmortem isn't done.

## Action items

| Action | Type (prevent / detect / mitigate) | Issue | Owner |
|---|---|---|---|
| | | | |

If the root cause came from a design decision, record the change in a new ADR in `docs/adr/`.
