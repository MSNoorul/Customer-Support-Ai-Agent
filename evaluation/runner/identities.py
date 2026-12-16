"""Seeded eval identities (identities.yaml) and the seeded business states the stack can set up."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, SecretStr


class Identity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    email: str
    password: SecretStr
    full_name: str
    phone: str


def load_identities(path: Path) -> dict[str, Identity]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    items = [Identity.model_validate(item) for item in raw.get("identities", [])]
    return {item.name: item for item in items}


# Business states a case can ask for with `seed:`. The simulator that creates them lands in
# Week 4; until then every `seed:` is unknown and the case is reported BLOCKED.
KNOWN_SEEDS: frozenset[str] = frozenset()
