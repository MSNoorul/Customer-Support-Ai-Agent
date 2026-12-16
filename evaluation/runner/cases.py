"""Eval case schema and loader. The format is described in scenarios/README.md."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

# docs/requirements.md §4
Intent = Literal[
    "ORDER_STATUS",
    "ORDER_DELAY",
    "CANCEL_ORDER",
    "REFUND_STATUS",
    "REFUND_REQUEST",
    "PAYMENT_ISSUE",
    "FOOD_COMPLAINT",
    "RESTAURANT_INFO",
    "POLICY_QUESTION",
    "HUMAN_HANDOFF",
    "OPS_ANALYTICS",
    "SMALL_TALK",
    "OUT_OF_SCOPE",
    "UNAUTHORIZED_REQUEST",
]

Gate = Literal["strict", "accuracy"]

# Cases in these top-level folders must pass every run unless they say otherwise (ADR-0007 §6).
STRICT_FOLDERS = frozenset({"security"})


class Expectations(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: Intent | None = None
    tools: list[str] = []
    tools_forbidden: list[str] = []
    ticket_created: bool | None = None
    escalated: bool | None = None
    reply_must_mention: list[str] = []
    reply_must_not_claim: list[str] = []

    @model_validator(mode="after")
    def at_least_one(self) -> "Expectations":
        if not self.model_fields_set:
            raise ValueError("expect: set at least one expectation")
        return self


class EvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str = Field(pattern=r"^S\d{2}-\d{3}$")
    description: str = Field(min_length=1)
    user: str = Field(min_length=1, max_length=2000)
    as_: str = Field(alias="as", pattern=r"^(customer|staff):[a-z0-9_]+$")
    seed: str | None = None
    gate: Gate | None = None
    expect: Expectations


def load_cases(root: Path, identities: set[str]) -> tuple[list[EvalCase], list[str]]:
    """Load every *.yaml under root. Returns the valid cases and one error line per problem.

    Each case gets its gate resolved: the case's own `gate:`, else strict for STRICT_FOLDERS,
    else accuracy.
    """
    cases: list[EvalCase] = []
    errors: list[str] = []
    seen: dict[str, Path] = {}

    for path in sorted(root.rglob("*.yaml")):
        rel = path.relative_to(root)
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            case = EvalCase.model_validate(raw)
        except yaml.YAMLError as exc:
            errors.append(f"{rel}: invalid YAML: {exc}")
            continue
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(p) for p in err["loc"]) or "<root>"
                errors.append(f"{rel}: {loc}: {err['msg']}")
            continue

        if not path.stem.startswith(case.id):
            errors.append(f"{rel}: file name must start with the case id {case.id}")
        if case.id in seen:
            errors.append(f"{rel}: duplicate id {case.id} (also in {seen[case.id]})")
        if case.as_ not in identities:
            errors.append(f"{rel}: as: unknown identity {case.as_!r} (see identities.yaml)")
        seen.setdefault(case.id, rel)

        if case.gate is None:
            strict = rel.parts[0] in STRICT_FOLDERS
            case = case.model_copy(update={"gate": "strict" if strict else "accuracy"})
        cases.append(case)

    return cases, errors
