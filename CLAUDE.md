@AGENTS.md

## Claude Code specifics

Project skills live in `.claude/skills/` (all `krisha-*`); prefer them over the generic ones.

- `/krisha-pr` is the one command for a contribution: it creates the issue and worktree, gets the design approved, builds, reviews, opens the PR, and later works through the review. It calls `/krisha-new-task` (features) or `/krisha-bug-fix` (bugs), which also work on their own.
- Work in a worktree (`scripts/worktree.sh <type>/<issue#>-<name>`), never on a branch in the main folder.
- Design non-trivial changes with `/krisha-system-design` first (screens: `/krisha-ui-design`, colours only from `frontend/palette.css`). Both read `.claude/design-profile.md`. No code until the design is approved in words.
- Before the PR: `/krisha-review --self`, plus `/simplify` and its architecture review when `scripts/ci/pr_size.py` says the change is large. `/krisha-pr` runs these. For auth, tools, prompts, RAG or money paths the review includes `/krisha-security`.
- Maintainers review with `/krisha-review <PR#>`.
- At the end of a working session: `/krisha-walkthrough`, then offer `/krisha-learn quiz` so the contributor can explain the change back in their own words.
- Hooks in `.claude/settings.json` block edits to `.env`, `*.gen.go` and applied migrations, and ask before changing an existing eval case. Don't work around a hook; if it blocks something legitimate, say so.
- Questions to the user: plain numbered text with lettered options and a recommendation.
