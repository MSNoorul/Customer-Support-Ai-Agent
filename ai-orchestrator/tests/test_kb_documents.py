"""Knowledge-base files: format, and what customer policies must not contain (AS-N04, AS-CT03)."""

from datetime import date
from pathlib import Path

import pytest

from app.rag.documents import InvalidKnowledgeBase, load_directory, parse_document

KB = Path(__file__).resolve().parents[2] / "knowledge-base"
URI = "knowledge-base/policies/x.md"
VALID = """---
title: Refund Policy
doc_type: POLICY
audience: customer
effective_from: 2026-12-25
---
# Refund Policy

## Timelines

5 to 7 business days.
"""


def test_front_matter_and_body_are_read():
    doc = parse_document(URI, VALID)
    assert (doc.source_uri, doc.title, doc.doc_type, doc.audience) == (
        URI,
        "Refund Policy",
        "POLICY",
        "customer",
    )
    assert doc.effective_from == date(2026, 12, 25)
    assert doc.body.startswith("# Refund Policy")


def test_checksum_ignores_line_endings_but_not_content():
    """Git on Windows checks files out with CRLF; that must not re-embed the whole KB."""
    lf, crlf = parse_document(URI, VALID), parse_document(URI, VALID.replace("\n", "\r\n"))
    assert len(lf.checksum) == 64
    assert lf.checksum == crlf.checksum
    assert lf.checksum != parse_document(URI, VALID.replace("5 to 7", "3 to 5")).checksum


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("---\ntitle", "title", "front matter"),
        ("audience: customer\n", "", "audience"),
        ("audience: customer", "audience: public", "audience"),
        ("doc_type: POLICY", "doc_type: NOVEL", "doc_type"),
        ("effective_from: 2026-12-25", "effective_from: soon", "effective_from"),
        ("title: Refund Policy", "title: Refund Policy\nowner: me", "owner"),
        ("title: Refund Policy", "title: A\ntitle: Refund Policy", "title"),
        ("# Refund Policy\n", "# Something Else\n", "title"),
        ("business days.", "business days [1].", "[1]"),
        ("## Timelines\n\n5 to 7 business days.\n", "", "no text"),
    ],
)
def test_invalid_file_is_rejected_with_a_reason(old, new, message):
    assert old in VALID
    with pytest.raises(InvalidKnowledgeBase) as exc:
        parse_document(URI, VALID.replace(old, new, 1))
    assert message in str(exc.value)
    assert URI in str(exc.value)


def test_source_uri_does_not_depend_on_where_the_folder_is_mounted(tmp_path):
    (tmp_path / "policies").mkdir()
    (tmp_path / "policies" / "refund.md").write_text(VALID, encoding="utf-8")
    (tmp_path / "README.md").write_text("not a policy", encoding="utf-8")
    docs = load_directory(tmp_path, "knowledge-base")
    assert [d.source_uri for d in docs] == ["knowledge-base/policies/refund.md"]


def test_every_invalid_file_is_reported_at_once(tmp_path):
    (tmp_path / "a.md").write_text("no front matter", encoding="utf-8")
    (tmp_path / "b.md").write_text("no front matter", encoding="utf-8")
    with pytest.raises(InvalidKnowledgeBase) as exc:
        load_directory(tmp_path, "knowledge-base")
    assert len(exc.value.errors) == 2


def test_empty_or_missing_folder_is_an_error_so_prune_cannot_wipe_the_kb(tmp_path):
    for folder in (tmp_path, tmp_path / "missing"):
        with pytest.raises(InvalidKnowledgeBase, match="no documents"):
            load_directory(folder, "knowledge-base")


def test_every_knowledge_base_file_is_valid():
    docs = load_directory(KB, "knowledge-base")
    assert {d.audience for d in docs} == {"customer", "staff"}
    assert len({d.title for d in docs}) == len(docs)  # a citation names the title


def test_customer_policies_never_mention_the_internal_limits():
    customer = [d for d in load_directory(KB, "knowledge-base") if d.audience == "customer"]
    assert customer
    for doc in customer:
        assert "₹" not in doc.body, doc.source_uri
        assert "business-api" not in doc.body, doc.source_uri
