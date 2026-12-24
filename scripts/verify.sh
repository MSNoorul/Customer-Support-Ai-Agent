#!/usr/bin/env bash
# Local pre-PR check: the same checks as CI, in one command. Works in Git Bash on Windows.
#
#   scripts/verify.sh          fast: format, lint, unit tests, contract sync, migrations, eval files
#   scripts/verify.sh --full   also: Go + Python integration tests (Docker) and a stack smoke test
#
# Writes .verify-report.md (gitignored). /krisha-pr reads it to tick the "verify" box,
# so it records the commit it ran against.
set -uo pipefail

FULL=0
[[ "${1:-}" == "--full" ]] && FULL=1

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
REPORT="$ROOT/.verify-report.md"
LOG_DIR="$(mktemp -d)"
FAILED=0
ROWS=()

venv_python() { # $1 = service dir
  for p in "$ROOT/$1/.venv/Scripts/python.exe" "$ROOT/$1/.venv/bin/python"; do
    [[ -x "$p" ]] && { echo "$p"; return 0; }
  done
  return 1
}

step() { # $1 = name, rest = command
  local name="$1"; shift
  local log="$LOG_DIR/${name//[^a-zA-Z0-9]/_}.log"
  printf '%-34s' "$name"
  if "$@" >"$log" 2>&1; then
    echo "PASS"; ROWS+=("| $name | PASS |")
  else
    echo "FAIL  (log: $log)"; tail -n 25 "$log" | sed 's/^/    /'
    ROWS+=("| $name | FAIL |"); FAILED=1
  fi
}

skip() { printf '%-34s%s\n' "$1" "SKIP ($2)"; ROWS+=("| $1 | SKIP: $2 |"); }

base_ref() {
  git rev-parse --verify -q origin/main >/dev/null && { echo origin/main; return; }
  echo main
}

# --- Go business-api -------------------------------------------------------------
if command -v go >/dev/null; then
  step "go: gofmt" bash -c 'cd backend/business-api && test -z "$(gofmt -l .)" || { gofmt -l .; exit 1; }'
  step "go: vet" bash -c 'cd backend/business-api && go vet ./...'
  step "go: unit tests" bash -c 'cd backend/business-api && go test ./...'
  # Regenerate into place and compare with the file as it is now (staged or not), then restore it.
  step "go: contract in sync (rule 8)" bash -c 'cd backend/business-api && f=internal/api/types.gen.go     && cp "$f" "$f.verify" && go generate ./internal/api; ok=$?; cmp -s "$f" "$f.verify" || ok=1; mv "$f.verify" "$f"     && { [ $ok -eq 0 ] || { echo "types.gen.go is out of date: run go generate ./internal/api"; exit 1; }; }'
  if (( FULL )); then
    step "go: integration tests" bash -c 'cd backend/business-api && go test -tags integration ./...'
  else
    skip "go: integration tests" "use --full"
  fi
else
  skip "go" "go not installed"
fi

# --- Python: ai-orchestrator ----------------------------------------------------------
if PY="$(venv_python ai-orchestrator)"; then
  step "orchestrator: ruff check" bash -c "cd ai-orchestrator && '$PY' -m ruff check ."
  step "orchestrator: ruff format" bash -c "cd ai-orchestrator && '$PY' -m ruff format --check ."
  if (( FULL )); then
    step "orchestrator: pytest (all)" bash -c "cd ai-orchestrator && '$PY' -m pytest -q"
  else
    step "orchestrator: pytest (unit)" bash -c "cd ai-orchestrator && '$PY' -m pytest -q -m 'not integration'"
  fi
else
  skip "orchestrator" "no ai-orchestrator/.venv (see README: Running tests)"
  FAILED=1
fi

# --- Python: evaluation + CI scripts ---------------------------------------------------
if PY="$(venv_python evaluation)"; then
  step "evals: ruff check" bash -c "cd evaluation && '$PY' -m ruff check ."
  step "evals: ruff format" bash -c "cd evaluation && '$PY' -m ruff format --check ."
  step "evals: case files valid" bash -c "cd evaluation && '$PY' -m runner --validate-only"
  step "evals: runner tests" bash -c "cd evaluation && '$PY' -m pytest -q"
  step "ci scripts + hooks: ruff" bash -c \
    "'$PY' -m ruff check scripts/ci .claude/hooks && '$PY' -m ruff format --check scripts/ci .claude/hooks"
  step "ci scripts + hooks: tests" "$PY" -m pytest -q -p no:cacheprovider scripts/ci .claude/hooks
  step "migrations forward-only (rule 7)" "$PY" scripts/ci/check_migrations.py --base "$(base_ref)"
else
  skip "evaluation" "no evaluation/.venv (see README: Running tests)"
  FAILED=1
fi

# --- Stack smoke --------------------------------------------------------------------
# All worktrees share one stack. Don't replace the containers another worktree is running.
stack_owner() {
  docker ps --filter label=com.docker.compose.project=ai-support \
    --format '{{.Label "com.docker.compose.project.working_dir"}}' 2>/dev/null | head -n 1 | tr '\\' '/'
}
OWNER="$(if (( FULL )); then stack_owner; fi)"
if [[ -n "$OWNER" && ! "$OWNER" -ef "$ROOT" ]]; then
  echo "The stack is running from $OWNER. Stop it there first: docker compose stop"
  ROWS+=("| stack smoke | FAIL: the stack is running from $OWNER |"); FAILED=1
elif (( FULL )); then
  step "stack: compose up --wait" docker compose up -d --build --wait --wait-timeout 300
  step "stack: business-api ready" curl -fsS "http://localhost:${BUSINESS_API_HOST_PORT:-8090}/readyz"
  step "stack: orchestrator ready" curl -fsS "http://localhost:${AI_ORCHESTRATOR_HOST_PORT:-8000}/readyz"
else
  skip "stack smoke" "use --full"
fi

# --- Report ---------------------------------------------------------------------------
{
  echo "# verify.sh report"
  echo
  echo "- Commit: \`$(git rev-parse HEAD)\` on \`$(git branch --show-current)\`"
  echo "- Uncommitted changes: $( [[ -z "$(git status --porcelain)" ]] && echo no || echo yes )"
  echo "- Mode: $( (( FULL )) && echo full || echo fast )"
  echo "- Finished: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "- Result: $( (( FAILED )) && echo FAIL || echo PASS )"
  echo
  echo "| Step | Result |"
  echo "|---|---|"
  printf '%s\n' "${ROWS[@]}"
} >"$REPORT"

echo
if (( FAILED )); then
  echo "verify: FAIL. Fix the steps above. Report: .verify-report.md"
  exit 1
fi
echo "verify: PASS. Report: .verify-report.md"
