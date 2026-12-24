"""Splits a Markdown policy into chunks, one or more per heading (architecture §7).

A chunk never mixes two sections, because a citation names the section it came from. Only a
section that is too long is split, and then its parts overlap so a rule cut in two still reads
whole in one of them.
"""

import math
import re
from dataclasses import dataclass

# Stored with each document: raise it when the output changes, so the next ingest re-chunks.
CHUNKER_VERSION = 1

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Chunk:
    section_path: str  # "Refund Policy > Refund timelines"
    content: str
    token_count: int  # estimate


def chunk_markdown(body: str, max_tokens: int = 500, overlap: float = 0.15) -> list[Chunk]:
    chunks = []
    for path, text in _sections(body):
        for part in _split(text, max_tokens, int(max_tokens * overlap)):
            chunks.append(Chunk(path, part, estimate_tokens(part)))
    return chunks


def estimate_tokens(text: str) -> int:
    """About 4 characters per token in English. Good enough to size chunks."""
    return math.ceil(len(text) / 4)


def _sections(body: str) -> list[tuple[str, str]]:
    """(heading path, text) per heading, skipping headings with no text of their own."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    path: list[tuple[int, str]] = []
    in_code = False
    for line in body.splitlines():
        if _FENCE.match(line):
            in_code = not in_code
        heading = None if in_code else _HEADING.match(line)
        if heading is None:
            sections[-1][1].append(line)
            continue
        level = len(heading[1])
        path = [(lv, title) for lv, title in path if lv < level] + [(level, heading[2])]
        sections.append((" > ".join(title for _, title in path), []))
    texts = [(name, "\n".join(lines).strip()) for name, lines in sections]
    return [(name, text) for name, text in texts if text]


def _split(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    if estimate_tokens(text) <= max_tokens:
        return [text]
    # Each piece leaves room for the overlap and the separator put in front of it.
    room = max_tokens - overlap_tokens - 1
    parts: list[str] = []
    current = ""
    for piece in _pieces(text, room):
        joined = f"{current}\n\n{piece}" if current else piece
        if estimate_tokens(joined) <= max_tokens:
            current = joined
            continue
        parts.append(current)
        tail = _tail(current, overlap_tokens)
        current = f"{tail}\n\n{piece}" if tail else piece
    return [*parts, current]


def _pieces(text: str, limit: int) -> list[str]:
    """Paragraphs; a paragraph over the limit becomes sentences, then words."""
    pieces = []
    for paragraph in re.split(r"\n\s*\n", text):
        if estimate_tokens(paragraph) <= limit:
            pieces.append(paragraph)
            continue
        for sentence in _SENTENCE_END.split(paragraph):
            if estimate_tokens(sentence) <= limit:
                pieces.append(sentence)
            else:
                pieces.extend(_word_groups(sentence, limit))
    return [p.strip() for p in pieces if p.strip()]


def _word_groups(text: str, limit: int) -> list[str]:
    groups, current = [], ""
    for word in text.split():
        joined = f"{current} {word}".strip()
        if current and estimate_tokens(joined) > limit:
            groups.append(current)
            joined = word
        current = joined
    return [*groups, current]


def _tail(text: str, limit: int) -> str:
    """The last whole words of `text` that fit in `limit` tokens."""
    words: list[str] = []
    for word in reversed(text.split()):
        if estimate_tokens(" ".join([word, *words])) > limit:
            break
        words.insert(0, word)
    return " ".join(words)
