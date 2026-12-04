"""Structure-aware chunking: chunks never cross a section heading, tables are split by row
with the section context repeated, and each chunk carries 'Title > Section' for context."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .extract import Section


@dataclass
class Chunk:
    id: str
    url: str
    title: str
    section: str
    text: str
    ord: int


def _words(s: str) -> int:
    return len(s.split())


def chunk_sections(url: str, title: str, sections: list[Section], max_words: int = 220,
                   overlap_words: int = 40) -> list[Chunk]:
    chunks: list[Chunk] = []
    sections = _merge_small(sections, min_words=max_words // 3, max_words=max_words)

    def emit(section: str, parts: list[str]) -> None:
        body = "\n".join(parts).strip()
        if not body:
            return
        cid = hashlib.sha1(f"{url}#{len(chunks)}#{body}".encode()).hexdigest()[:16]
        chunks.append(Chunk(id=cid, url=url, title=title, section=section, text=body, ord=len(chunks)))

    for sec in sections:
        heading = sec.heading or title
        buf: list[str] = []
        size = 0
        for block in sec.blocks:
            pieces = block.text.split("\n") if block.kind == "table" else [block.text]
            if block.kind == "text" and _words(block.text) > max_words:
                words = block.text.split()
                step = max_words - overlap_words
                pieces = [" ".join(words[i:i + max_words]) for i in range(0, len(words), step)]
            for piece in pieces:
                w = _words(piece)
                if buf and size + w > max_words:
                    emit(heading, buf)
                    # carry a short overlap of plain text, never half a table
                    tail = buf[-1] if block.kind == "text" and _words(buf[-1]) <= overlap_words else None
                    buf, size = ([tail], _words(tail)) if tail else ([], 0)
                buf.append(piece)
                size += w
        emit(heading, buf)
    return chunks


def _merge_small(sections: list[Section], min_words: int, max_words: int) -> list[Section]:
    """Fold short neighbouring sections together (keeping their headings as text) so a page
    of one-paragraph sections doesn't become a pile of context-free fragments."""
    from .extract import Block

    merged: list[Section] = []
    for sec in sections:
        size = sum(_words(b.text) for b in sec.blocks)
        prev = merged[-1] if merged else None
        prev_size = sum(_words(b.text) for b in prev.blocks) if prev else 0
        if prev and (prev_size < min_words or size < min_words) and prev_size + size <= max_words:
            if sec.heading:
                prev.blocks.append(Block("text", sec.heading + ":"))
            prev.blocks.extend(sec.blocks)
            if sec.heading and sec.heading not in prev.heading:
                prev.heading = f"{prev.heading}; {sec.heading}" if prev.heading else sec.heading
        else:
            merged.append(Section(sec.heading, list(sec.blocks)))
    return merged


def chunk_context(c: Chunk) -> str:
    """Text that gets embedded/indexed: the breadcrumb plus the body."""
    crumb = c.title if c.section in ("", c.title) else f"{c.title} > {c.section}"
    return f"{crumb}\n{c.text}"
