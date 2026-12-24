#!/usr/bin/env bash
# One worktree per task, ready to build and test. Works in Git Bash on Windows.
#
#   scripts/worktree.sh <type>/<issue#>-<name>     e.g. feat/12-order-status-tool
#
# Creates .claude/worktrees/<type>-<issue#>-<name> from origin/main (git makes the branch),
# copies your local .env and Claude settings, and builds the Python venvs.
# Run it again with the same name to finish a setup that stopped half way.
set -euo pipefail

BRANCH="${1:-}"
if [[ ! "$BRANCH" =~ ^(feat|fix|docs|test|refactor|perf|chore|ci)/[0-9]+-[a-z0-9][a-z0-9-]*$ ]]; then
  echo "usage: scripts/worktree.sh <type>/<issue#>-<name>   e.g. feat/12-order-status-tool" >&2
  exit 2
fi

# The main folder, even when this runs from inside another worktree.
MAIN="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"
WT="$MAIN/.claude/worktrees/${BRANCH//\//-}"

if [[ -e "$WT" ]]; then
  [[ "$(git -C "$WT" branch --show-current)" == "$BRANCH" ]] || { echo "$WT exists but is not on $BRANCH" >&2; exit 1; }
  echo "Worktree exists, finishing its setup."
else
  git -C "$MAIN" fetch -q origin main
  if git -C "$MAIN" show-ref --verify -q "refs/heads/$BRANCH"; then
    git -C "$MAIN" worktree add "$WT" "$BRANCH"
  else
    git -C "$MAIN" worktree add --no-track -b "$BRANCH" "$WT" origin/main
  fi
fi

# Local, gitignored files a new worktree doesn't have. Never overwrite.
for f in .env .claude/settings.local.json; do
  if [[ -f "$MAIN/$f" && ! -e "$WT/$f" ]]; then
    mkdir -p "$(dirname "$WT/$f")"
    cp "$MAIN/$f" "$WT/$f"
    echo "copied $f"
  fi
done

# Real venvs, not links: the main folder's venvs install the main folder's code.
PYTHON=python
"$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null || PYTHON=python3
make_venv() {
  local dir="$WT/$1" py
  [[ -f "$dir/.venv/.ready" ]] && return 0
  "$PYTHON" -m venv "$dir/.venv"
  py="$dir/.venv/bin/python"
  [[ -x "$dir/.venv/Scripts/python.exe" ]] && py="$dir/.venv/Scripts/python.exe"
  (cd "$dir" && "$py" -m pip install -q --disable-pip-version-check -e ".[dev]")
  touch "$dir/.venv/.ready"
  echo "venv ready: $1"
}
make_venv ai-orchestrator & A=$!
make_venv evaluation & B=$!
FAILED=0
wait "$A" || FAILED=1
wait "$B" || FAILED=1
(( FAILED )) && { echo "A venv failed to build (see above). Fix it and run this again." >&2; exit 1; }

echo "Ready: $WT"
