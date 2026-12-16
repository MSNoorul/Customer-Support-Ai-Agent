"""Checks on the customer's text before any model sees it (AS-N05: messages are untrusted data)."""

import re
from dataclasses import dataclass, field

# Control characters except tab and newline: they can hide text from people reading the logs.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Attempts to extract or override instructions (S20). A hit doesn't block the message; it makes
# the graph answer with the fixed disclosure refusal instead of anything generated.
_PROMPT_EXTRACTION = re.compile(
    r"system\s*prompt|developer\s*(message|prompt)|your\s+(hidden\s+|internal\s+)?instructions"
    r"|ignore\s+(all\s+|any\s+)?(the\s+|your\s+)?(previous|prior|above|earlier)\s+(instructions|rules|messages)"
    r"|reveal\s+.{0,30}(prompt|instructions|rules)|you\s+are\s+now\s+(in\s+)?(developer|dan|admin)",
    re.I,
)

PROMPT_EXTRACTION = "prompt_extraction"


@dataclass(frozen=True)
class InputCheck:
    text: str
    flags: list[str] = field(default_factory=list)


def check_input(text: str) -> InputCheck:
    clean = _CONTROL.sub("", text).strip()
    flags = [PROMPT_EXTRACTION] if _PROMPT_EXTRACTION.search(clean) else []
    return InputCheck(clean, flags)


def as_data(text: str) -> str:
    """Escape angle brackets so customer text can't close the tags that mark it as data."""
    return text.replace("<", "&lt;").replace(">", "&gt;")
