# Hosting

Where each part of the system runs at each version, what it costs, and what we deliberately don't host. The deployment design itself is in [architecture.md §10](architecture.md#10-deployment); this document covers the options and their limits.

> **Limits checked on 2026-12-24.** Free tiers change often. Re-check the provider's pricing page before relying on a number, and update this file when one changes. Figures marked *(unverified)* came from secondary sources and conflicted.

## 1. Principles

1. **Free first.** Pay only when no free option can do the job, up to about **$10/month in total for hosting**. LLM spend is tracked separately and capped by the daily budget (NFR-18).
2. **The demo is a portfolio, not a product.** No SLA, synthetic data only ([requirements §1.2](requirements.md#12-out-of-scope-v1)). Cold starts are acceptable.
3. **Nothing public before the safety basics.** Before any public deploy we need login and per-user rate limits, a hard daily LLM budget, and a clear release-blocker list ([requirements §8](requirements.md#8-release-blocking-defects)).
4. **Same containers everywhere.** Local compose, the free tier and a VM run the same images. Only configuration changes.
5. **Load tests never target free tiers.** They run locally or on our own VM with the fake LLM ([architecture §11.1](architecture.md#111-preconditions-already-in-the-design)).

## 2. Options at a glance

| Option | Monthly cost | Good for | Main limits |
|---|---|---|---|
| **A. Local compose** | $0 | Development, evals, load tests, failure drills (v0.1 onwards) | Your laptop only; Docker capped at about 7.4 GB |
| **B. Free tier** (Render + Neon + Upstash + Cloudflare Pages + Grafana Cloud + Langfuse Cloud) | $0 + LLM | Public demo link (v1.0) | Cold starts, 512 MB instances, shared free hours, 1 GB database |
| **C. One small VM** running compose (Hetzner, or Oracle Cloud Always Free) | about €0–6 + LLM | No cold starts; simulation, game days, a stable demo (v1.1) | You patch and back up the server yourself |
| **D. B + C together** | about €6 + LLM | Free-tier demo stays public; the VM runs the simulator and drills | Two environments to keep in step |

**Recommendation:** A now, B at v1.0, and add C at v1.1 only if cold starts hurt the demo or we need an always-on simulation box.

## 3. What runs where, by version

| Component | v0.1–v0.6 | v1.0 (public demo) | v1.1 (simulation) | v2.x |
|---|---|---|---|---|
| business-api | Local compose | Render free web service | VM (compose, 3 replicas) | VM / k3d locally |
| ai-orchestrator | Local compose | Render free web service | VM (compose, 2 replicas) | VM / k3d locally |
| refund-service | — | — | — | VM / k3d locally |
| Postgres + pgvector | Local container | Neon free (two databases) | VM container (or Neon) | VM container |
| Redis | Local container | Upstash free | VM container | VM container |
| Kafka | Local, compose profile (from v0.5) | **Not hosted**: demo polls `GET /api/v1/events` ([architecture §10.2](architecture.md#102-free-tier-demo-week-9)) | VM, compose profile | VM / k3d |
| React apps | Vite dev server | Cloudflare Pages | Cloudflare Pages | Cloudflare Pages |
| Traces (AI view) | Langfuse Cloud (optional) | Langfuse Cloud | Langfuse Cloud | Langfuse Cloud |
| Metrics, logs, traces | Local Grafana stack (profile) | Grafana Cloud | Grafana Cloud | Grafana Cloud |
| Simulator, k6 | Local | — (never against free tier) | VM | VM / k3d |

## 4. Free tier details (option B)

| Service | Used for | Free allowance (checked 2026-12-24) | What it means for us |
|---|---|---|---|
| [Render](https://render.com/docs/free) | business-api, ai-orchestrator containers | 750 instance-hours per workspace per month; spins down after 15 min without inbound traffic; about 1 min to wake; 512 MB RAM and 0.1 CPU *(unverified)*; may restart at any time; no persistent disk | Two always-on services would use about 1,460 h, so **let them sleep**. Don't add keep-alive pings. The Go API (about 20 MB, starts in under 1 s) is fine; check the orchestrator's memory under load before launch |
| [Neon](https://neon.com/docs/introduction/plans) | Postgres 17 + pgvector, both databases | 100 CU-hours per project per month; 1 GB storage per project; scales to zero after 5 min; pgvector included | Keep the KB small. Use two Neon projects (business, AI) to get 1 GB each. Writes fail when storage is full; there is no surprise bill |
| [Upstash Redis](https://upstash.com/pricing/redis) | Rate limits, caches | 500K commands per month, 256 MB, no card needed | Enough for demo rate limiting. Rate limiting fails closed when Redis is down ([architecture §8](architecture.md#8-failure-handling)) |
| Cloudflare Pages | Static React apps | Free static hosting with a monthly build quota *(not re-checked)* | Build in CI and deploy the `dist/` folder |
| [Grafana Cloud](https://grafana.com/pricing/) | Metrics, logs, traces, alerts | 14-day retention; 50 GB/month each for logs and traces; free metrics allowance not confirmed *(unverified)* | Keep label cardinality low (no user IDs as labels) |
| [Langfuse Cloud](https://langfuse.com/pricing) Hobby | LLM traces, prompt versions, scores | 50K units per month (traces + observations + scores); 30 days of data; 2 users *(unverified)*; no paid overage | Sample traces from eval runs; always trace demo runs |

Render's free Postgres expires after 30 days, so we use Neon for the database instead.

## 5. Paid options up to $10/month (option C)

| Option | Price | Notes |
|---|---|---|
| Hetzner Cloud, smallest shared x86 (CX23, which replaces CX22) | about €5.49–5.99/month excl. VAT *(unverified; prices rose twice in 2026)* | Enough for compose with memory limits: Postgres, Redis, both services, nginx. Add Kafka only during drills. Check [hetzner.com/cloud](https://www.hetzner.com/cloud) before you buy |
| Oracle Cloud Always Free, Ampere A1 (ARM) | $0 | Reported cut in June 2026 from 4 OCPU / 24 GB to **2 OCPU / 12 GB** for free-tier accounts *(unverified)*. Capacity is often unavailable in popular regions, and idle instances can be reclaimed. Images must be built for `linux/arm64` |
| Render paid instance (one service) | about $7/month *(not re-checked)* | Removes cold starts for the orchestrator only. Pick this only if the demo must feel instant and we don't want to run a server |

**When we pay:** only when one of these happens, and the decision is recorded in an ADR:

1. Cold starts make the public demo unusable (more than 2 minutes, or SSE breaks on wake).
2. The simulation or failure drills (v1.1) need an always-on environment that a laptop can't provide.
3. Neon's 1 GB storage or 100 CU-hours run out after we have optimised.

## 6. What we will NOT host, and why

| Not hosted | Why | Instead |
|---|---|---|
| Managed Kafka | No useful free tier; the cheapest options cost more than our whole budget | Kafka runs locally and on the VM during drills. The demo polls the events API ([ADR-0005](adr/0005-defer-kafka-use-transactional-outbox.md)) |
| Managed Kubernetes (EKS, GKE, AKS) | Control plane and node costs are far above $10/month, and Kubernetes teaches nothing new until v2.1 | k3d on a laptop or the VM for v2.1 ([architecture §11.2](architecture.md#112-stages) stage 6) |
| Self-hosted Langfuse | Needs Postgres, ClickHouse, Redis and blob storage: too heavy for the laptop and the VM | Langfuse Cloud Hobby |
| Local LLMs or embedding models | No GPU; CPU inference doesn't fit the Docker memory budget | Hosted APIs |
| Real customer data or payments | Out of scope; legal and privacy risk | Synthetic seed data only |
| A production SLA | Free tiers sleep and restart | NFR-03 (99.5%) is measured only on the VM, as a learning exercise |

## 7. LLM keys and cost

| Use | Provider | Who pays |
|---|---|---|
| Local development and contributor evals | Gemini free tier ([ADR-0010](adr/0010-gemini-as-eval-stand-in.md)). Limits are per Google project and shown in AI Studio; free-tier rate limits are low, so **pace eval runs** | Each contributor uses their own key |
| Unit tests, load tests | Fake LLM (`LLM_PROVIDER=fake`) | Free |
| Release evals (before each version is marked done) | Claude (Haiku router, Sonnet reply) | Maintainer key, run by the maintainer |
| Public demo | Cheapest configured model, per-user rate limits, a hard daily budget | Maintainer key; the demo stops answering with the LLM when the budget is spent and returns the fallback reply (NFR-20) |

Keys never go into CI for pull requests from forks.

## 8. Secrets and configuration

- Secrets live only in **platform environment variables**: Render env groups, the Neon and Upstash dashboards, GitHub Actions secrets, or a root-only `.env` on the VM. Never in the repo, images, logs or traces (NFR-17).
- [`.env.example`](../.env.example) lists every variable with a fake value. Add new variables there in the same PR.
- The JWT signing key is generated per environment with `business-api gen-dev-key`. Each environment has its own key, so a leaked demo token is useless anywhere else.
- Database roles from [database.md](database.md) are kept in every environment: `business_app`, `ai_app` and `analytics_ro`, never the superuser.
- If a secret leaks, rotate it first, then remove it from history, and write it up using the operations runbooks.

## 9. Deploying the v1.0 demo (outline)

```mermaid
flowchart LR
    pr[PR merged to main] --> ci[CI: tests + evals gate]
    ci --> img[Build images<br/>push to GHCR]
    img --> mig[Run migrations<br/>one-shot job against Neon]
    mig --> deploy[Render deploy hook<br/>business-api, then orchestrator]
    deploy --> smoke[Smoke: /readyz + one scripted chat]
    ci --> pages[Build React apps<br/>Cloudflare Pages]
```

- Migrations are forward-only ([AGENTS.md](../AGENTS.md) rule 7), so a deploy never needs a down-migration. Roll back by redeploying the previous image.
- Deploy business-api before the orchestrator, so new tools never call endpoints that don't exist yet.
- The details (workflow file, environments, approval gate) are designed in Week 9 with `/krisha-system-design` and recorded in an ADR.

## 10. Sources

- Render: [Deploy for free](https://render.com/docs/free), [Do Render apps sleep?](https://render.com/articles/do-render-apps-sleep-or-have-cold-starts)
- Neon: [Plans](https://neon.com/docs/introduction/plans), [Free plan limits](https://neon.com/faqs/free-plan-limits-and-quotas)
- Upstash: [Redis pricing](https://upstash.com/pricing/redis)
- Grafana Cloud: [Free tier](https://grafana.com/products/cloud/free-tier), [Pricing](https://grafana.com/pricing/)
- Langfuse: [Pricing](https://langfuse.com/pricing)
- Hetzner: [Better Stack review 2026](https://betterstack.com/community/guides/web-servers/hetzner-cloud-review/), [vpsbenchmarks CX22](https://vpsbenchmarks.com/hosters/hetzner/plans/cx22)
- Oracle: [Always Free resources](https://docs.oracle.com/iaas/Content/FreeTier/resourceref.htm), [InfoQ on the 2026 limit change](https://infoq.com/news/2026/07/oracle-cloud-free-tier-limits/)
- Gemini: [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)
