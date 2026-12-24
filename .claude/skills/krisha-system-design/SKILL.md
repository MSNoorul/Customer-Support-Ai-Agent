---
name: krisha-system-design
description: >-
  Design how a change to the AI Customer Support Agent will be built (feature, fix, agent graph or tool, schema, API, perf, infra) and get it approved before any code: write the design from the real code and docs (requirements, architecture, ADRs), review what breaks in production, render a review page with Architecture, API, Database and Review tabs, approve or revise, then save it. Reads .claude/design-profile.md. Use for "design X", "plan this fix", "system design for…". Called by krisha-new-task and krisha-bug-fix for non-trivial work. NOT for screens (see krisha-ui-design).
argument-hint: '[issue number | short description of the feature or fix]'
---

# Design a Change, Get It Approved

Target: $ARGUMENTS

`krisha-ui-design` is the approval gate for a screen. This skill is the same gate for
everything behind the screen. **No implementation starts until the user
approves the design in words.** A change that touches both runs both, and the
user reviews them on one page (Gate 4.2).

Files in this skill's folder (`.claude/skills/krisha-system-design/` (repo-relative), quote the path
— it may contain a space): [design-template.md](design-template.md),
[review-page.html](review-page.html), [bundle.mjs](bundle.mjs).

## The project profile

Per-project facts live in **`.claude/design-profile.md`** at the project root
(shared with `krisha-ui-design`). Read it first. The sections this skill uses; any
missing one is discovered from `CLAUDE.md` / `AGENTS.md`, `README*`, `docs/`
and the code:

| Section | What it holds |
|---|---|
| `## Reading list` | Architecture rules, architecture/spec docs (which sections when), domain docs |
| `## Architecture rules` | The allowed edges (e.g. "services never call each other; use events"), data ownership, tenancy |
| `## Hot zones` | Areas needing extra steps (money, auth, migrations on live tables, the edge) and the step for each |
| `## Patterns` | Existing helpers for retries, breakers, queues, polling, caching — reuse before inventing |
| `## Review checklist` | The project's review rules a design can answer |
| `## Self-check` | Project rules beyond the generic self-check (config per environment, timezone, audit logging) |
| `## Environments` | The deploy targets a config key or migration must exist in |
| `## Store` | Design folder (default `docs/design/`); committed or not (default not); issue tracker command |

No profile: after Gate 1, offer once to write what you found to
`.claude/design-profile.md`, in the shape of
[design-profile.example.md](design-profile.example.md). Where the profile and this skill disagree, the
profile wins; `CLAUDE.md` / `AGENTS.md` win over both.

```
/krisha-system-design "<task>"
   │
   ├─ Gate 0  classify   type · tier (skip | lite | full) · risk flags · filename
   ├─ Gate 1  ground     rules · architecture docs · earlier designs
   │                     · contracts · owning code · every consumer · real data
   ├─ Gate 2  design     the doc in 4 parts: Architecture · API · Database · Review
   ├─ Gate 3  review     checklist + 2 reviewers (full) → verify each finding
   │                     → keep only CONFIRMED / PLAUSIBLE → write the risks
   ├─ Gate 4  present    review page (+ the UI mockup behind a switch) → render
   │                     check → review card
   │                     ── user: Approve | Approve with notes | Revise | Reject ──
   ├─ Gate 5  save       bundle → design folder · link in the issue · scope locked
   └─ Gate 6  validate   diff vs design → tests per risk → status IMPLEMENTED
```

## Hard rules

1. **No code before APPROVED.** Until Gate 4 ends in approval, write only the
   design doc and scratchpad files: no code, schema, migration or config.
2. **Approval comes from the user, in this session, in words:** "approve",
   "approved", "go ahead with the design", or the Approve option at Gate 4. A
   question, silence or "looks good?" is not approval.
3. **Approval locks the scope.** A build that needs something the design does
   not name stops, amends the doc, bumps the version and gets the delta approved.
4. **Every claim about today's system has evidence:** a `path:line`, a query
   result or a log line, labelled **observed**, **code-read** or **assumed**.
5. **The Review tab shows only verified findings**, CONFIRMED or PLAUSIBLE.
   Rejected ones stay in the doc with the reason.
6. **Staging is the session scratchpad.** The doc and page reach the project
   only at Gate 5. Never publish them to any other host unless the user asks.
7. **Unknowns stay visible.** Never drop a ❓ to make the design look finished.

---

## Gate 0: Classify

1. **Type** (one or more): `feature` · `change` · `bug` · `schema` · `api` ·
   `architecture` · `perf` · `infra` · `agent` (an agent, workflow, or a tool
   an agent calls).
2. **Tier:**

   | Tier | When | What you produce |
   |---|---|---|
   | **skip** | Typo, copy, comment or docs-only change, or a one-line fix whose cause is proven | One line: "design skipped: <reason>" |
   | **lite** | Inside one module/service/app; no contract, schema, event, config or secret change | The doc's lite sections, the checklist, the page, approval |
   | **full** | Adds or changes an endpoint, RPC, tool, agent, table, migration, event, worker, config key, secret or third-party call; touches 2+ services/apps; any infra change | Every section, 2 reviewers, the page, approval |

   If unsure, pick the bigger tier.
3. **Risk flags:** any profile hot zone makes the tier full and adds its steps.
4. **Filenames** (stamp from `date +%Y%m%d-%H%M`): doc
   `<scratchpad>/system-<kebab-slug-max-40>-<stamp>.md`, page the same with
   `.html`. A revision keeps both names and bumps the version.

## Gate 1: Ground the design in the real system

Read before you design; never design from memory or the issue text.

1. **Rules and architecture** — the profile's reading list: rules whole, then
   the architecture docs (list a long doc's `##` headings, read the sections the
   change touches), then the domain doc. When a doc and the code disagree, the
   code wins; note the drift under Unknowns.
2. **Earlier designs** in the design folder for the same area or issue. Extend
   one rather than start over (Gate 2.6).
3. **The code:** the issue and its acceptance criteria word for word
   (`gh issue view <N> --comments` if GitHub); the contracts (proto, OpenAPI,
   types); the owning module's entry points (routes, handlers, consumers,
   workers, cron), its latest migrations, the edge/routing config.
4. **Every consumer** of what will change: grep the event name, table/column,
   endpoint and type name across the whole repo.
5. **Real data** when the design depends on it (row counts, NULLs in a column
   becoming NOT NULL, event rates). **Ask before querying production.**
6. **Agent work:** the project's agent docs and the framework's own docs, so
   the framework's feature is used instead of a custom one.

For a wide area, fan out one `Explore` agent per service and keep only their
conclusions.

**A bug needs its root cause, not the symptom:** the symptom as observed; the
mechanism with a `path:line`; the evidence (reproduction, log, query or failing
test). If you cannot prove it, label it **hypothesis** and make "prove it" the
first build step. Then ask "why was this possible?" once more.

## Gate 2: Write the design

Copy `design-template.md` to the scratchpad under the doc filename and fill it
in. Its four parts are the four tabs of the review page. Show signatures,
tables, payloads and diagrams — never function bodies.

### 2.1 Architecture

- **System context** (Mermaid `flowchart` with `layout: elk`): subgraphs for
  clients, edge, services, stores and third parties; new nodes `:::new`,
  changed `:::mod`; at most 25 nodes, or split it.
- **Flow** (`sequenceDiagram`), entry to end; a `stateDiagram-v2` when the
  change adds or moves a state.
- Every edge is one the profile's architecture rules allow. An edge they forbid
  is a design defect.
- **Third-party calls:** one card each — timeout, retry / backoff / jitter,
  breaker, idempotency, rate limit or quota, connection pool, fallback, cost.
  Reuse the profile's patterns first; say why when none fits.
- **Agents:** one card each — framework, model, trigger, prompt, memory,
  visible tools, guardrails, evals, cost per run, latency, and what the
  framework already provides.
- Events (producer, every consumer, idempotency key), patterns, config.

### 2.2 API

One block per endpoint, RPC, tool, event handler or worker that is new or
changed. Method: `GET` `POST` `PUT` `PATCH` `DELETE` `RPC` `TOOL` `EVENT`
`WORKER` (the page builds filter chips from these). Each block: the contract
diff, auth, the route, errors, files with line ranges, migrations, events, what
old clients see, and the tests.

**The flow is a text diagram (the API's low-level design), not Mermaid.** Each
step has `layer`, `step`, `ref` (`path:line`), `change` (NEW / MODIFY), `via`
(the hop: protocol, client and pool, event, queue), `async` (drawn `┆`), and
`detail` lines: concurrency, timeout, retry/backoff, breaker, pool, cache key
and TTL, transaction scope, idempotency.

A `TOOL` block also has `tool`: `mode` (read / write), `served_at`, `confirm`
(who approves a write), `visible_to`, `tenant` (from the executor context,
never the model).

### 2.3 Database

A Mermaid `erDiagram` of tables touched, new columns marked `"NEW"`. One block
per table: columns, indexes and the query each serves, relations, the
migration, the backfill, the locks at production's row count, the down migration.

### 2.4 Review — written in Gate 3.

### 2.5 Extra sections, only when needed

A block the four tabs lack (rollout per environment, state machine, cost model,
backfill plan) goes in `sections` with `tab`, `title`, `kind` (`table` · `list`
· `text` · `mermaid`). Prefer an existing tab; add **at most one** new tab.

### 2.6 Carry over what an earlier design got right

If the design folder has one for the same issue or area: a table of each
earlier decision → **kept** / **changed** (why) / **dropped** (why).

### 2.7 Self-check

Every box is yes, or the doc says why not:

- [ ] Every rule in the profile's architecture rules holds.
- [ ] Contracts change first; no field is invented outside a typed contract.
- [ ] Each state write and its event share one transaction (or an outbox).
- [ ] Consumers are idempotent; duplicate and out-of-order delivery is handled.
- [ ] Every query is scoped to its tenant/owner where the app is multi-tenant.
- [ ] Every new constraint backfills existing rows in the same migration.
- [ ] Every external call has a timeout, a retry policy and a fallback.
- [ ] A failure in a side concern (alerts, analytics, notifications) cannot
      roll back the business write it rides on.
- [ ] Old clients (installed app builds, cached frontends) still work, or the
      design says what they see.
- [ ] Every consumer from the Gate 1 grep appears in the design.
- [ ] A test per acceptance criterion, and one that fails first.
- [ ] Agent work: tools live with the data they touch, take ids not free text,
      need a person to confirm every write, take the tenant from context; evals
      and a cost per run exist.
- [ ] Every item in the profile's self-check.

## Gate 3: Review the design

The Review tab must let the user decide from it alone: what breaks in
production, and only findings that hold up.

### 3.1 Checklist (every tier)

Apply each profile review-checklist item a design can answer: pass / warn /
fail / n.a. with evidence. Skip checks that need a diff.

### 3.2 Two reviewers (full tier)

Launch two `general-purpose` agents **in one message**. Give each the doc path
and the code paths, **never your conclusions**. Each returns at most 10
findings, ranked, each with the scenario that breaks and a `path:line`.

> **Production-break reviewer.** Read-only. Review `<doc>` against `<paths>`.
> Find what breaks when this ships: migrations on existing rows and their
> locks, deploy order, old clients, a config key missing in one environment,
> duplicate or out-of-order events, a crash between write and event, concurrent
> writers, a slow or down third party, retries that charge or send twice,
> tenant leaks, a side concern that can roll back business work. For agent work
> also: prompt injection through tool output, a write tool without
> confirmation, a tenant or id taken from the model, runaway loops and token cost.

> **Architecture reviewer.** Read-only. Review `<doc>` against `<paths>` and
> the project's architecture rules. Judge scalability (state the assumed load),
> extensibility, reliability, security and operability. Find a simpler design
> meeting the same acceptance criteria if one exists. Name the trade-off of
> each big decision. List every acceptance criterion the design misses.

### 3.3 Verify every finding

| Verdict | Rule | Where it goes |
|---|---|---|
| **CONFIRMED** | Seen in code or data, with the ref | Review tab + doc |
| **PLAUSIBLE** | Mechanism traced in code, not reproduced | Review tab + doc |
| rejected | Already handled, or cannot happen | The doc only, with the reason |

Fold each accepted finding into the design as "fix in design" or "open". Then
write the verdict (`ready` · `conditions` · `not-ready`), five scores with
numbers, and the trade-offs.

### 3.4 Write each risk for a decision-maker

The reader knows basic development, maybe not distributed systems. Say what
happens to users, operations, the database or other services — not the
code-level finding. Every **high** risk has:

| Field | What to write |
|---|---|
| `id` + `title` | `R1. First deployment replays old events` — the effect, not the code |
| `problem` | 2–3 plain sentences |
| `example` | 3–6 numbered steps of how it happens, with real numbers |
| `impact` | Effect on users, ops, the database, other services |
| `fix` | 1–3 bullets (or "Proposed fix in the design") |
| `evidence` | `path:line` |
| `blocker` + `condition` | `true` when approval depends on it, with "Approval blocker until …" |

High risks first; medium and low sit behind a button (write them shorter:
`problem`, `fix`). A risk longer than ~12 lines is two risks or too much detail.
The example JSON in `review-page.html` shows the exact shape.

## Gate 4: Present for approval

### 4.1 Build the review page

Copy `review-page.html` to the scratchpad under the page filename. Replace
**only** the JSON in `<script id="design">`; the example JSON is the schema,
and a missing key hides its block. Fill it from the doc so the two agree. Set
`meta.repo_root` (absolute, forward slashes) so every `path:line` opens in VS
Code. Keys `1`–`5` switch tabs.

### 4.2 A screen and a system: one page, two views

When the task also has a `krisha-ui-design` mockup, keep it in the same scratchpad and
set `"ui": { "src": "<mockup>.html", "summary": "…" }` in `meta`. The page
shows a **System design | UI** switch; `#ui` opens on the mockup. One approval
covers both.

### 4.3 Check it renders — do not assume

```bash
CHROME="<chrome or msedge path>"   # Windows: /c/Program Files/Google/Chrome/Application/chrome.exe
F="<page, forward slashes>"
for t in architecture api database review; do
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --virtual-time-budget=20000 \
    --window-size=1400,1700 --screenshot="<scratchpad>/sd-$t.png" "file:///$F#$t"
done
```

Look at the images: every diagram draws (a Mermaid error shows as an error
box), no tab is empty or shows `[object …]`, `#ui` shows the mockup when there
is one. Fix and repeat, then open the page for the user.

### 4.4 The review card (terminal, one screen)

```
System design — <title>                         Status: IN_REVIEW · v<N>
Type: <types> · Tier: <tier> · Risk: <flags or none>
Verdict     <Ready | Approve with conditions | Not ready> — <one line>

Root cause  <one line>  (<path:line>) [observed | code-read | hypothesis]
Pick        <option> — <one line>.  Rejected: <option> (<why>)
Impact      <n> services · <n> APIs (<n> new) · <n> tools · <n> tables · <n> events
High risks  R1 <title> — <impact in one line>  [blocker | fix in design | open]
Tests       <n> new · fails-first: <test name>
Decide      Q1 <question> — recommend <answer>

Page  <full scratchpad path>.html        Doc  <full scratchpad path>.md
```

### 4.5 Ask

AskUserQuestion: each open question that changes the build as its own
question, recommended option first; then *"Approve the system design for
`<title>` (v<N>)?"*: **Approve (recommended)** · **Approve with notes** ·
**Revise** (change, bump version, add a change-log row, re-render, ask again) ·
**Reject** (status `REJECTED` with the reason, stop).

On Approve, stamp the doc's status block (`APPROVED`, version, approver, date
and time, notes) and set `meta.status` to match.

## Gate 5: Save, then build to the design

1. **Bundle** one self-contained page with the doc (and mockup) inside:
   ```bash
   node .claude/skills/krisha-system-design/bundle.mjs "<page>.html" "<page>-bundled.html" --doc "<design>.md" [--ui "<mockup>.html"]
   ```
   The page gets a **Design doc (.md)** button. Render-check it as in 4.3.
2. **Checkpoint** — AskUserQuestion: *"Save the design to `<design folder>`?"*
   **Save (recommended)** · **Keep in scratchpad only** · **Keep revising** ·
   **Cancel**.
3. **Save** the bundled page as `system-<slug>-<stamp>.html` and the doc as
   `.md` into the design folder: `docs/design/` in the **main folder**, not the
   worktree, which is deleted after the merge. `git add` only if the
   profile says designs are committed.
4. **Link** it in the issue if there is one (e.g. `gh issue comment <N> --body
   "System design (approved v<N>): <path>"`) — ask first, it is outward-facing.
   The folder is gitignored, so a path alone is useless to a reviewer: include
   the decision, the file list, the high risks and the tests.
5. **Profile** — if there was none, offer once to write `.claude/design-profile.md`.
6. **Build** in the order of the design's file lists.
7. **Scope lock:** a file, table, event, endpoint, tool, config key or secret
   the design does not name, a different option, or a dropped criterion or
   test stops the build: amend, bump, show only the delta, re-approve. Names,
   helpers and file splits inside one module need no re-approval.

## Gate 6: Validate against the design

1. **Design vs diff:** compare changed files with the design's file lists;
   explain each extra or missing file.
2. **Tests:** every acceptance criterion and every high risk has a test that
   ran; the fails-first test was seen to fail.
3. **Status:** set the doc to `IMPLEMENTED` with the PR/commit and save the new
   version over the same files.
4. **Report** a table: design item → done / changed (approved in v<N>) / not done (why).

## Gotchas

- **Designing from the issue text.** Issues describe symptoms; causes and
  consumers live in the code. Do Gate 1 every time.
- **A missed consumer.** The Gate 1 grep finds readers nobody listed.
- **A constraint that passes CI and fails in production.** CI runs on empty
  databases; a new CHECK or NOT NULL meets real rows first on deploy.
- **State write and event not atomic.** A crash between them leaves state no
  consumer sees.
- **A side concern inside the business transaction** can fail and roll back
  the order it describes. Savepoint, or write one row inline and do the rest
  after commit.
- **A retry that is not idempotent** charges or sends twice.
- **Mermaid that does not render:** an unquoted label with `( ) [ ] { } :`, a
  node named `end`, a missing `---` around ELK front matter. Gate 4.3 catches them.
- **Reviewer findings shown as is.** Agents report confident false positives;
  Gate 3.3 drops them.
- **The design drifts during the build.** Gate 5's scope lock.
- **Spaces in paths** (e.g. a Windows username): quote every path in Bash.

## Related

- `krisha-ui-design` — the screen's gate; Gate 4.2 joins the two.
