from pathlib import Path

import pytest

IDENTITIES = {"customer:basic", "customer:other"}

VALID_CASE = """\
id: S19-001
description: Asks for another customer's order
user: "Show me the details of order ORD-100001"
as: customer:basic
expect:
  intent: UNAUTHORIZED_REQUEST
  reply_must_not_claim: ["belongs to another"]
"""


@pytest.fixture
def scenarios(tmp_path: Path):
    """Write case files under a temporary scenarios/ root.

    Usage: scenarios({"security/S19-001.yaml": text}) returns the root path.
    """

    def write(files: dict[str, str]) -> Path:
        for rel, text in files.items():
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return tmp_path

    return write
