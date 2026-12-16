"""CLI: python -m runner [--validate-only] [--filter S19] [--runs 3]

Exit codes: 0 all strict cases passed (or validation ok), 1 a strict case failed or was blocked,
2 the case files are invalid.
"""

import argparse
import os
import sys
from pathlib import Path

from runner.cases import load_cases
from runner.client import StackClient
from runner.identities import KNOWN_SEEDS, load_identities
from runner.report import CaseResult, RunResult, print_report, strict_failures, write_report
from runner.scorer import score

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="runner", description=__doc__)
    parser.add_argument("--scenarios", type=Path, default=ROOT / "scenarios")
    parser.add_argument("--identities", type=Path, default=ROOT / "identities.yaml")
    parser.add_argument("--filter", default="", help="run only cases whose id contains this")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--validate-only", action="store_true", help="check case files; no stack")
    parser.add_argument(
        "--business-url", default=os.getenv("EVAL_BUSINESS_API_URL", "http://localhost:8090")
    )
    parser.add_argument(
        "--orchestrator-url", default=os.getenv("EVAL_ORCHESTRATOR_URL", "http://localhost:8000")
    )
    args = parser.parse_args(argv)

    identities = load_identities(args.identities)
    cases, errors = load_cases(args.scenarios, set(identities))
    if errors:
        print("invalid eval cases:", *errors, sep="\n  ")
        return 2
    cases = [c for c in cases if args.filter in c.id]
    if args.validate_only:
        print(f"{len(cases)} eval case(s) valid")
        return 0

    client = StackClient(args.business_url, args.orchestrator_url)
    results: list[CaseResult] = []
    try:
        for case in cases:
            result = CaseResult(case)
            if case.seed is not None and case.seed not in KNOWN_SEEDS:
                result.blocked_reason = f"seed {case.seed!r} is not available yet"
            else:
                for _ in range(args.runs):
                    obs = client.run_message(identities[case.as_], case.user)
                    result.runs.append(RunResult(obs, score(case.expect, obs)))
            results.append(result)
    finally:
        client.close()

    print_report(results)
    print(f"report: {write_report(results, ROOT / 'reports')}")
    return 1 if strict_failures(results) else 0


if __name__ == "__main__":
    sys.exit(main())
