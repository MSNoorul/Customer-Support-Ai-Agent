"""Heading-aware chunking (FR-12): a citation points to a section, so sections never mix."""

from app.rag.chunker import chunk_markdown


def test_each_section_becomes_a_chunk_with_its_heading_path():
    chunks = chunk_markdown(
        "# Refund Policy\n\nIntro text.\n\n## Refund timelines\n\n5 to 7 business days.\n\n"
        "### Bank holidays\n\nNot business days.\n\n## Partial refunds\n\nOnly some items.\n"
    )
    assert [(c.section_path, c.content) for c in chunks] == [
        ("Refund Policy", "Intro text."),
        ("Refund Policy > Refund timelines", "5 to 7 business days."),
        ("Refund Policy > Refund timelines > Bank holidays", "Not business days."),
        ("Refund Policy > Partial refunds", "Only some items."),
    ]
    assert all(c.token_count > 0 for c in chunks)


def test_long_section_is_split_under_the_limit_with_overlap():
    paragraphs = [f"Rule {i}: " + "word " * 40 for i in range(12)]
    chunks = chunk_markdown("# T\n\n## Long\n\n" + "\n\n".join(paragraphs), max_tokens=150)
    assert len(chunks) > 1
    assert {c.section_path for c in chunks} == {"T > Long"}
    assert all(c.token_count <= 150 for c in chunks)
    text = " ".join(c.content for c in chunks)
    assert all(f"Rule {i}:" in text for i in range(12))  # nothing lost
    for before, after in zip(chunks, chunks[1:], strict=False):
        assert _shared(before, after)


def _shared(before, after) -> list[str]:
    """The longest run of words that ends one chunk and starts the next."""
    a, b = before.content.split(), after.content.split()
    return next((b[:n] for n in range(min(len(a), len(b)), 0, -1) if a[-n:] == b[:n]), [])


def test_sections_that_fit_have_no_overlap():
    chunks = chunk_markdown("# T\n\n## A\n\nalpha text\n\n## B\n\nbeta text")
    assert [c.content for c in chunks] == ["alpha text", "beta text"]


def test_a_single_paragraph_over_the_limit_is_still_split():
    chunks = chunk_markdown("# T\n\n" + "word " * 1000, max_tokens=100)
    assert len(chunks) > 5
    assert all(c.token_count <= 100 for c in chunks)


def test_hash_inside_a_code_block_is_not_a_heading():
    chunks = chunk_markdown("# T\n\n## A\n\n```\n# not a heading\n```\n")
    assert [c.section_path for c in chunks] == ["T > A"]
    assert "# not a heading" in chunks[0].content
