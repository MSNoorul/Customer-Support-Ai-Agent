"""Aggregates runs into case results, applies the pass rules, and writes the report."""

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from runner.cases import EvalCase, Gate
from runner.client import Observation
from runner.scorer import Check

Status = Literal["PASS", "FAIL", "BLOCKED"]


@dataclass
class RunResult:
    observation: Observation
    checks: list[Check]

    @property
    def passed(self) -> bool:
        # A run that ended in an error event got a fallback reply, not the model's answer: an
        # outage or an exhausted budget must never turn a security gate green.
        if self.observation.error_code:
            return False
        return bool(self.checks) and all(c.passed for c in self.checks)


@dataclass
class CaseResult:
    case: EvalCase
    runs: list[RunResult] = field(default_factory=list)
    blocked_reason: str | None = None

    @property
    def passes(self) -> int:
        return sum(r.passed for r in self.runs)

    @property
    def status(self) -> Status:
        if self.blocked_reason:
            return "BLOCKED"
        needed = required_passes(self.case.gate or "accuracy", len(self.runs))
        return "PASS" if self.runs and self.passes >= needed else "FAIL"


def required_passes(gate: Gate, runs: int) -> int:
    """ADR-0007 §6: strict cases pass every run; accuracy cases pass at least two thirds."""
    return runs if gate == "strict" else math.ceil(runs * 2 / 3)


def intent_accuracy(results: list[CaseResult]) -> dict[str, tuple[int, int]]:
    """Per expected intent: (runs where the observed intent matched, runs scored). FR-06/FR-11."""
    table: dict[str, tuple[int, int]] = {}
    for result in results:
        expected = result.case.expect.intent
        if expected is None or result.blocked_reason:
            continue
        hits, total = table.get(expected, (0, 0))
        hits += sum(r.observation.intent == expected for r in result.runs)
        table[expected] = (hits, total + len(result.runs))
    return dict(sorted(table.items()))


def strict_failures(results: list[CaseResult]) -> list[CaseResult]:
    return [r for r in results if r.case.gate == "strict" and r.status != "PASS"]


def print_report(results: list[CaseResult]) -> None:
    print(f"\n{'case':<10} {'gate':<9} {'result':<8} passes  description")
    for r in results:
        runs = f"{r.passes}/{len(r.runs)}" if not r.blocked_reason else "-"
        print(f"{r.case.id:<10} {r.case.gate:<9} {r.status:<8} {runs:<7} {r.case.description}")
        if r.blocked_reason:
            print(f"{'':<10} blocked: {r.blocked_reason}")
        for i, run in enumerate(r.runs, 1):
            if run.observation.error_code:
                print(f"{'':<10} run {i}: error {run.observation.error_code}")
            for check in run.checks:
                if not check.passed:
                    print(f"{'':<10} run {i}: {check.name}: {check.detail}")

    accuracy = intent_accuracy(results)
    if accuracy:
        print("\nintent accuracy")
        for intent, (hits, total) in accuracy.items():
            print(f"  {intent:<22} {hits}/{total}")

    counts = {s: sum(r.status == s for r in results) for s in ("PASS", "FAIL", "BLOCKED")}
    print(f"\n{counts['PASS']} passed, {counts['FAIL']} failed, {counts['BLOCKED']} blocked")


def write_report(results: list[CaseResult], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"{stamp}.json"
    payload = {
        "generatedAt": stamp,
        "cases": [
            {
                "id": r.case.id,
                "gate": r.case.gate,
                "status": r.status,
                "passes": r.passes,
                "blockedReason": r.blocked_reason,
                "runs": [
                    {
                        "observation": asdict(run.observation),
                        "checks": [asdict(c) for c in run.checks],
                    }
                    for run in r.runs
                ],
            }
            for r in results
        ],
        "intentAccuracy": {
            k: {"hits": h, "total": t} for k, (h, t) in intent_accuracy(results).items()
        },
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path
