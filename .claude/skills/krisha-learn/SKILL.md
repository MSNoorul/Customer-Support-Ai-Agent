---
name: krisha-learn
description: >-
  Learning mode for the AI Customer Support Agent: a tutor that teaches by asking, not by telling. Three modes. explain (a topic, flow, PR or branch: the concept first in this codebase's terms, then the code, then 1–2 check questions); quiz (3–5 Socratic questions on a PR or branch: how it works, what breaks in production, which rules and ADRs apply, system-design what-ifs; hints before answers; returns the learner's own answers verbatim, which krisha-pr uses for the PR's Understanding section); design (the learner designs a feature themselves, requirements → API → data → failure modes → scaling, then compares with docs/architecture.md). Use for "/krisha-learn", "teach me X", "quiz me on my PR", "help me understand this change", "let me design the refund flow myself". NOT for a visual LLD page (see krisha-explain) or a diff summary (see krisha-walkthrough).
argument-hint: 'explain <topic|flow|PR#|branch> | quiz <PR#|branch> | design <feature>'
---

# Learn by answering

Target: $ARGUMENTS

Most code here can be written with AI. What can't be outsourced is **understanding**: why the
LLM only proposes, why a refund needs an idempotency key, what happens when the provider is
down. This skill is the tutor for that. Contributors choose to use it. Nobody is required to,
except that krisha-pr uses the quiz for the PR's Understanding section.

Teaching rules (all modes):

1. **Ask before telling.** Never give the answer before the learner has tried. A wrong attempt
   is useful information.
2. **Hint ladder.** After an incomplete answer: hint 1 (where to look: a file or doc section) →
   hint 2 (the key idea, as a question) → the model answer, with `path:line` refs.
3. **Ground everything in this repo.** Concepts are explained with this codebase's files, ADRs
   and requirement IDs, not generic textbook examples.
4. **First principles.** Prefer "what problem would you hit without this?" to "this is how it
   works". Let them re-derive the decision, then show the ADR that made it.
5. **One question at a time.** Wait for the answer. Keep each turn short.
6. **Honest feedback.** Say what was right, what was missing and what was wrong. No empty praise.

Pick the mode from `$ARGUMENTS`. If none was given, ask:
`1. Mode? A) explain a topic or flow B) quiz me on my branch/PR (recommended before opening a PR) C) design a feature myself`

## Mode: explain `<topic | flow | PR# | branch>`

1. **Find the material.** Topic → the docs section and ADR (e.g. idempotency → architecture §6,
   ADR-0005; run lock → ADR-0009; grounding → AGENTS.md rule 2, agent-spec §4). Flow → the code path.
   PR/branch → `gh pr diff` / `git diff origin/main...HEAD`.
2. **Warm-up question** (before explaining): "What do you think goes wrong if <the thing> didn't
   exist?" Use their answer to pitch the explanation at the right level.
3. **Concept** in ≤ 10 lines, in this codebase's terms (names of tables, nodes, endpoints).
4. **The code**: 2–4 `path:line` refs that implement it, in execution order. For a long agent
   flow, offer `/krisha-explain` for the step-through page instead of pasting code.
5. **Check**: 1–2 questions that need the concept applied to a new case (e.g. "a customer
   double-clicks Cancel; walk me through what each layer does").

## Mode: quiz `<PR# | branch>`

Used by krisha-pr (Gate 4) and on its own.

1. Read the diff, the linked requirement (FR/NFR/Sxx) and the touched docs/ADRs. Don't show
   the learner your notes.
2. Ask 3–5 questions, one at a time. Always include the three PR-template questions, phrased for this
   change:
   - **How it works**: "Walk me through what happens, end to end, when <trigger> after your change."
   - **What breaks**: "What could break in production here, and what protects against it?"
     Push on the real ones: provider down or 429, duplicate request, wrong owner, slow DB,
     malformed LLM output, the run budget.
   - **Rules and decisions**: "Which AGENTS.md rules or ADRs does this touch, and how does the code follow them?"
   Optional system-design what-ifs (pick what fits): 10× traffic · two replicas of this service ·
   the LLM returns a fact that isn't in a tool result · the same message arrives twice · Postgres restarts mid-run.
3. After each answer: feedback, then the hint ladder if needed. Let them **revise** their answer
   after feedback. The revision is still their own words.
4. **Return the final answers verbatim.** Never rewrite, polish, translate or extend them. If krisha-pr
   called this, hand back:
   ```
   1. How it works: <their final answer, verbatim>
   2. What could break: <verbatim>
   3. Rules and decisions: <verbatim>
   ```
   CI needs ≥ 60 words total. If they're short, say so and ask them to expand. Don't pad.
5. End with a short score card (not shared in the PR unless they want): what they clearly
   understand, what to read next (one or two doc sections or files).

If they say "just write it for me": explain that the Understanding section must be their own
(reviewers ask follow-up questions, and the score's 5th dimension depends on it), and offer
the hint ladder instead.

## Mode: design `<feature>`

The learner designs; you interview. Typical features: a roadmap feature card
([docs/roadmap.md](../../../docs/roadmap.md)), e.g. RAG citations, refund approvals, the
delayed-order graph, rate limiting.

Walk the steps one at a time, asking first and commenting after:

| Step | Ask |
|---|---|
| 1. Requirements | Which FR/NFR/Sxx? What does "done" look like? What's out of scope? |
| 2. Actors and trust | Who calls it? What input is untrusted (customer text, LLM output, KB docs)? Where is the decision made (Go or the graph)? |
| 3. API | Endpoint or tool shape, idempotency, errors (404 vs 403), what the contract change looks like |
| 4. Data | Tables, constraints that make it correct (unique index, CHECK), money and time types, migration |
| 5. Flow | Sequence: graph nodes, LLM calls, tool calls, the run budget |
| 6. Failure modes | Provider down, timeout, duplicate, partial failure, what the customer sees |
| 7. Scale and operate | What breaks at 10×/100×? What metric or trace tells you it's broken? |
| 8. Tests first | Which failing test or eval case would you write first? |

At the end, compare their design with `docs/architecture.md`, the ADRs and (if it exists)
the code. Show agreements, differences and the reason for each documented decision. A
difference is not automatically wrong: if theirs is better, suggest they propose an ADR.
Offer to turn the result into a `/krisha-system-design` draft.

## Learning log (optional, local)

If they want a record, write a short log (date, mode, topic, what clicked, what to read next)
to the session scratchpad and give them the full path. Don't commit it to the repo unless
they explicitly ask.

## Gotchas

- **Answer leakage.** Showing the diff summary before the quiz gives the answers away. Ask first.
- **Quiz on the wrong code.** Use the PR's head, not your local main. Check `git rev-parse HEAD`.
- **Generic answers** ("it handles errors properly") get a follow-up: "which error, where, and
  what does the customer see?"
- **Language.** If they answer in another language or mixed English, accept it and keep the PR
  text verbatim. Feedback can be in their language.

## Related skills

- `krisha-pr`: uses quiz mode for the Understanding section.
- `krisha-explain`: visual, step-through LLD of a flow, good after an explain session.
- `krisha-system-design`: turn a design-mode result into a design for approval.
- `krisha-walkthrough`: summary of what a branch changed.
