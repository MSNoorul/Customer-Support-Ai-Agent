"""Reads and validates the knowledge-base Markdown files (format: knowledge-base/README.md)."""

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.rag.chunker import chunk_markdown

FIELDS = ("title", "doc_type", "audience", "effective_from")
DOC_TYPES = ("POLICY", "SOP", "GUIDE", "FAQ")  # same values as the kb_documents CHECK
AUDIENCES = ("customer", "staff")

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.S)
_TITLE = re.compile(r"^#\s+(.+?)\s*$", re.M)
# [1] is how the model will cite a source, so policy text must not contain it.
_MARKER = re.compile(r"\[\d+\]")


@dataclass(frozen=True)
class KbDocument:
    source_uri: str  # "knowledge-base/policies/refund-policy.md", wherever the folder is mounted
    title: str
    doc_type: str
    audience: str
    effective_from: date
    body: str
    checksum: str


class InvalidKnowledgeBase(Exception):
    """One or more files can't be loaded. `errors` has one line per problem."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def parse_document(source_uri: str, text: str) -> KbDocument:
    # Git on Windows checks out CRLF. The same policy must have the same checksum everywhere.
    text = text.replace("\r\n", "\n")
    match = _FRONT_MATTER.match(text)
    if match is None:
        raise InvalidKnowledgeBase([f"{source_uri}: front matter is missing"])
    fields, errors = _fields(match[1])
    body = match[2].strip()

    errors += [f"{name} is missing" for name in FIELDS if not fields.get(name)]
    for name, allowed in (("doc_type", DOC_TYPES), ("audience", AUDIENCES)):
        if fields.get(name) and fields[name] not in allowed:
            errors.append(f"{name} must be one of {', '.join(allowed)}")
    effective_from = date.min
    if fields.get("effective_from"):
        try:
            effective_from = date.fromisoformat(fields["effective_from"])
        except ValueError:
            errors.append("effective_from must be a date like 2026-12-25")
    heading = _TITLE.search(body)
    if heading is None or heading[1] != fields.get("title"):
        errors.append("the # heading must be the same as title")
    if marker := _MARKER.search(body):
        errors.append(f"{marker[0]} looks like a citation marker; reword it")
    if not chunk_markdown(body):
        errors.append("the document has no text")
    if errors:
        raise InvalidKnowledgeBase([f"{source_uri}: {e}" for e in errors])

    return KbDocument(
        source_uri=source_uri,
        title=fields["title"],
        doc_type=fields["doc_type"],
        audience=fields["audience"],
        effective_from=effective_from,
        body=body,
        checksum=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


def load_directory(root: Path, prefix: str) -> list[KbDocument]:
    """Every *.md under root except README files. Reports all invalid files at once."""
    documents, errors = [], []
    for path in sorted(root.rglob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        uri = f"{prefix}/{path.relative_to(root).as_posix()}"
        try:
            documents.append(parse_document(uri, path.read_text(encoding="utf-8")))
        except InvalidKnowledgeBase as exc:
            errors += exc.errors
        except UnicodeDecodeError:
            errors.append(f"{uri}: not UTF-8 text")
    if not documents and not errors:
        # A wrong mount looks like an empty folder. With --prune it would withdraw everything.
        errors.append(f"no documents found in {root}")
    if errors:
        raise InvalidKnowledgeBase(errors)
    return documents


def _fields(block: str) -> tuple[dict[str, str], list[str]]:
    """`key: value` lines. Four plain fields don't need a YAML dependency."""
    fields: dict[str, str] = {}
    errors = []
    for line in block.splitlines():
        if not line.strip():
            continue
        name, colon, value = line.partition(":")
        name = name.strip()
        if not colon or name not in FIELDS:
            errors.append(f"unknown front matter line {line.strip()!r}")
        elif name in fields:
            errors.append(f"{name} appears twice")
        else:
            fields[name] = value.strip()
    return fields, errors
