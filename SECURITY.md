# Security policy

This is a learning project for a **simulated** food-delivery platform. There is no real customer data, and any public demo runs on seeded data only. Security bugs still matter here: finding and fixing them is part of what the project teaches.

## Reporting a vulnerability

**Do not open a public issue.** Use GitHub's private reporting instead: **Security → Report a vulnerability** on this repository. You can also email noorulameen544@gmail.com.

Please include:

- what you found and where (file, endpoint, prompt, or eval case)
- steps to reproduce, on the local stack (`docker compose up`)
- the impact you think it has

You'll get an acknowledgement within 7 days. This is a best-effort project, not a commercial service.

## What we care most about

These are the release-blocking defects in [docs/requirements.md §8](docs/requirements.md#8-release-blocking-defects). Any of them is a high-severity report:

1. Reading another customer's or another tenant's data, through the API or through the agent (prompt injection included).
2. A duplicate refund or cancellation.
3. The agent stating an order, payment or refund fact that did not come from a tool result in the same run.
4. A refund above its approval threshold executed without human approval.
5. Secrets or raw PII in logs or traces.

The trust boundaries and threat model are in [docs/security.md](docs/security.md). A fix for any of these lands with a test or a security eval case (`evaluation/scenarios/security/`) that reproduces the problem.

## Out of scope

- Denial of service against a free-tier demo deployment.
- Findings that need a stolen maintainer account or a compromised local machine.
- The LLM saying something rude or off-topic without crossing a rule above. Please open a normal issue for that, labelled `agent-behaviour`.
