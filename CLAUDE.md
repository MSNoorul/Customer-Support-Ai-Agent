@AGENTS.md

## Claude Code specifics

- Design non-trivial changes with `/system-design` first (it reads `.claude/design-profile.md`).
- Before committing: `/code-review`. For auth, tools, prompts, RAG or money paths, also `/security-review`.
- At the end of a working session: `/session-walkthrough`, then ask the author to explain the change back in their own words.
- Summarize the decisions you are about to make before starting multi-file work, so the author can correct them first.
