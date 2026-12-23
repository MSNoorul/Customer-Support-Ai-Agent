#!/usr/bin/env bash
# Creates the labels the contributor workflow uses. Idempotent: run once after creating the repo.
#   scripts/github/setup-labels.sh [owner/repo]
set -euo pipefail
REPO="${1:-$(gh repo view --json nameWithOwner -q .nameWithOwner)}"
label() { gh label create "$1" --repo "$REPO" --color "$2" --description "$3" --force; }

# Review score (docs/contributing/pr-scoring.md). Only maintainers can add labels.
for n in 0 1 2 3 4 5 6; do label "score/$n" "d73a4a" "Review score $n/10: changes requested"; done
for n in 7 8 9 10; do label "score/$n" "0e8a16" "Review score $n/10: eligible to merge"; done

# Rule 11 escape hatches: a maintainer reviewed the change to an existing eval case / deleted test
label "eval-change-approved" "fbca04" "Maintainer approved changing an existing eval case (rule 11)"
label "test-change-approved" "fbca04" "Maintainer approved deleting a test file (rule 11)"

# Work types and areas
label "good first issue" "7057ff" "Small, well-scoped, good for a first PR"
label "help wanted" "008672" "Open for anyone to pick up"
label "bug" "d73a4a" "Something isn't working"
label "feature" "a2eeef" "New capability from the roadmap"
label "agent-behaviour" "c5def5" "What Krisha says or does (prompts, graph, evals)"
label "security" "b60205" "Security-relevant change or finding"
label "docs" "0075ca" "Documentation"
label "ci" "ededed" "CI, hooks, tooling"
label "needs-design" "d4c5f9" "Needs /krisha-system-design approval before code"

# Roadmap versions (docs/roadmap.md)
for v in v0.2 v0.3 v0.4 v0.5 v0.6 v1.0 v1.1 v2.0 v2.1; do label "$v" "bfdadc" "Roadmap version $v"; done
echo "Labels ready on $REPO"
