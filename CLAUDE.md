@AGENTS.md

## Claude Code specifics

Project skills live in `.claude/skills/` (all `krisha-*`); prefer them over the generic ones.

- Start work with `/krisha-new-task` (features) or `/krisha-bug-fix` (bugs). They run the gates below.
- Design non-trivial changes with `/krisha-system-design` first (screens: `/krisha-ui-design`). Both read `.claude/design-profile.md`. No code until the design is approved in words.
- Before committing: `/krisha-review --self` (or `/code-review`). For auth, tools, prompts, RAG or money paths, also `/krisha-security`.
- Open PRs with `/krisha-pr`. Maintainers review with `/krisha-review <PR#>`.
- At the end of a working session: `/krisha-walkthrough`, then offer `/krisha-learn quiz` so the contributor can explain the change back in their own words.
- Hooks in `.claude/settings.json` block edits to `.env`, `*.gen.go` and applied migrations, and ask before changing an existing eval case. Don't work around a hook; if it blocks something legitimate, say so.
- Questions to the user: plain numbered text with lettered options and a recommendation.
