# Maintainer setup: publishing the repo and onboarding contributors

One-time steps for the maintainer, in order. Each step says whether it's a command or a click in the GitHub UI.

## 0. If this machine also has a work GitHub account

`gh` and git credentials are machine-wide, so a work login can end up pushing personal projects. Give this project its own identity:

```bash
# 1. A gh login used only by this project (your work login stays the default elsewhere)
export GH_CONFIG_DIR="$HOME/.config/gh-personal"      # PowerShell: $env:GH_CONFIG_DIR = "$HOME\.config\gh-personal"
gh auth login --hostname github.com --git-protocol https --web --scopes "admin:public_key,workflow"
gh api user --jq .login                                # must print your PERSONAL login

# 2. An SSH key only for the personal account, behind a host alias
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_personal -C "<personal email>"
gh ssh-key add ~/.ssh/id_ed25519_personal.pub --title "<machine> - personal"
#    ~/.ssh/config:  Host github-personal / HostName github.com / User git /
#                    IdentityFile ~/.ssh/id_ed25519_personal / IdentitiesOnly yes
git remote add origin git@github-personal:<personal-login>/Customer-Support-Ai-Agent.git

# 3. Personal commit identity for this repo only
git config --local user.email "<personal email>"
```

Then, in `.claude/settings.local.json` (gitignored), set `{"env": {"EXPECTED_GH_USER": "<personal-login>", "GH_CONFIG_DIR": "<the gh-personal path>"}}`. The project's account guard hook then blocks every `gh` and `git push` that would run as any other account. A local `.git/hooks/pre-push` that rejects remotes outside your account adds a second lock that works outside Claude Code too.

## 1. Before going public

- [ ] History has no secrets. CI's gitleaks job scans every PR; for the full history run `docker run --rm -v "$PWD:/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo`.
- [ ] Commits use a public email: `git log --all --format='%ae' | sort -u`.
- [ ] `.env` is not tracked: `git ls-files .env` prints nothing.

## 2. Create the repo (private first)

Keep it private until CI is green, so the first public impression is a working project.

The onboarding work (CI gates, templates, skills) goes straight to `main` as the starting point. It can't arrive through a PR, because `pr-checks` runs the gate script from the *base* branch and `main` doesn't have it yet.

```bash
git checkout main && git merge --ff-only oss-onboarding
gh repo create MSNoorul/Customer-Support-Ai-Agent --private --source . --remote origin \
  --description "AI customer-support agent (Go + Python/LangGraph) for a simulated food-delivery platform. A learning project built like production."
git push -u origin main
scripts/github/setup-labels.sh
gh repo edit --enable-discussions --enable-wiki=false --delete-branch-on-merge \
  --enable-squash-merge --enable-merge-commit=false --enable-rebase-merge=false
```

Then test the gates with a tiny PR (e.g. fix a typo) and check that `ci-gate`, `pr-description` and `review-score` all report on it.

## 3. Settings (UI)

**Settings → General**
- Features: Issues ✓, Discussions ✓, Projects ✓ (optional board for the roadmap).
- Pull Requests: squash merging only; "Default to PR title" for the squash commit message; auto-delete head branches ✓.

**Settings → Actions → General**
- Fork pull request workflows from outside collaborators: **Require approval for first-time contributors**.
- Workflow permissions: **Read repository contents** (the default). Leave "Allow GitHub Actions to create and approve pull requests" off.

**Settings → Advanced Security** (free for public repos)
- Private vulnerability reporting ✓ (SECURITY.md points here)
- Dependabot alerts ✓, Dependabot security updates ✓
- Secret scanning ✓, Push protection ✓

**Settings → Secrets and variables → Actions**
- `GEMINI_API_KEY`: free key from Google AI Studio, used only by `nightly.yml`. Command: `gh secret set GEMINI_API_KEY`.

## 4. Protect `main` (UI: Settings → Rules → Rulesets → New branch ruleset)

The status checks must have run once before you can select them. Do this after the first PR's CI has run.

- Name `main`, enforcement **Active**, target the default branch.
- ✓ Restrict deletions · ✓ Block force pushes · ✓ Require linear history
- ✓ Require a pull request: 1 approval, dismiss stale approvals on push, **require review from Code Owners**, require conversation resolution
- ✓ Require status checks: `ci-gate`, `pr-description`, `review-score`; require branches to be up to date
- Bypass list: **Repository admin, "For pull requests only"**. GitHub doesn't let you approve your own PR, so while you're the only maintainer, you merge your own PRs through the bypass. Still open them as PRs, fill the template and add your own `score/N` label: `review-score` accepts the owner's label without an approval. Remove the bypass once there's a second maintainer.

## 5. Go public

```bash
gh repo edit --visibility public --accept-visibility-change-consequences
```

Then add topics so people can find it: `gh repo edit --add-topic ai-agents,langgraph,golang,fastapi,rag,llm-evaluation,system-design,learning-project`.

## 6. Seed the work queue

- One issue per feature card in [docs/roadmap.md](../roadmap.md) for the **next** version only, labelled with the version and `feature`. Later versions stay on the roadmap until their turn, so people don't build v2 features before v0.3 works.
- 3–5 `good first issue` issues using the issue template: small, fully specified, each teaching one concept (a missing test case, an eval case for an existing scenario, a doc diagram, a CI script test).
- Pin an issue or Discussion "Start here", linking CONTRIBUTING.md.

## 7. Announce in the group

Suggested message:

> I've opened up our AI customer-support agent project: https://github.com/MSNoorul/Customer-Support-Ai-Agent
> It's a learning project built like production: Go business API + Python/LangGraph agent, RAG, evals, observability, load and failure testing, all on free tiers.
> Start with CONTRIBUTING.md. If you use Claude Code, run `/krisha-onboard`. Pick a `good first issue`, and `/krisha-pr` will help you open the PR.
> Every PR needs screenshots of it running locally and an explanation in your own words, and it gets a review score (7/10 to merge). The point is to understand what we build, not just ship it.

## 8. Ongoing

| Cadence | Task |
|---|---|
| Each PR | `/krisha-review <PR#>`, score label, squash merge ([reviewing-prs.md](reviewing-prs.md)) |
| Daily | Glance at the nightly run; a red eval is a `bug` issue with the report attached |
| Weekly | Merge or close Dependabot PRs; triage new issues; add `good first issue` labels |
| Per version | Check exit criteria in the roadmap, tag a release (`gh release create v0.2 --generate-notes`), open the next version's issues |
