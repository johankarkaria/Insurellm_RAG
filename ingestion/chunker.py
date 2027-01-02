"""Structure-aware recursive chunking with a contextual header on each chunk."""

import hashlib
import re
from collections.abc import Callable
from functools import lru_cache
from pathlib import PurePosixPath
from app.config import settings


HEADING = re.compile(r"^(#{1,6})\s+(.*)")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@lru_cache(maxsize=1)
def _encoder():
    import tiktoken

    return tiktoken.get_encoding("cl100k_base")    # used by text-embedding-3


def count_tokens(text: str) -> int:
    return len(_encoder().encode(text, disallowed_special=()))


def split_sections(text: str) -> list[tuple[list[str], str]]:
    """Return (heading path, body) for every non-empty section."""
    sections, stack, body, in_code = [], [], [], False

    def flush():
        content = "\n".join(body).strip("\n")
        if content.strip():
            sections.append(([title for _, title in stack], content))
        body.clear()

    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            in_code = not in_code
        match = None if in_code else HEADING.match(line)
        if match:
            flush()
            level = len(match.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, match.group(2).strip()))
        else:
            body.append(line)
    flush()
    return sections


def split_block(block: str, limit: int, count: Callable) -> list[str]:
    """Break an oversized block at the most natural boundary available."""
    if count(block) <= limit:
        return [block]

    lines = block.split("\n")
    if len(lines) > 2 and lines[0].lstrip().startswith("|"):    # table
        header = "\n".join(lines[:2])                           # repeat on each piece
        room = limit - count(header)
        if room > 0:
            rows = pack(lines[2:], room, 0, count, "\n")
            return [f"{header}\n{part}" for part in rows]

    for parts, joiner in ((lines, "\n"), (SENTENCE_END.split(block), " "), (block.split(" "), " ")):
        if len(parts) > 1:
            pieces = [p for part in parts for p in split_block(part, limit, count)]
            return pack(pieces, limit, 0, count, joiner)
    return [block]                                              # one unbreakable word


def pack(pieces: list[str], limit: int, overlap: int, count: Callable, joiner: str) -> list[str]:
    """Fill chunks up to the limit, carrying whole trailing pieces as overlap."""
    chunks, current = [], []
    for piece in pieces:
        if current and count(joiner.join(current + [piece])) > limit:
            chunks.append(joiner.join(current))
            tail = []
            for old in reversed(current):
                if count(joiner.join([old] + tail)) > overlap:
                    break
                tail.insert(0, old)
            current = tail if count(joiner.join(tail + [piece])) <= limit else []
        current.append(piece)
    if current:
        chunks.append(joiner.join(current))
    return chunks


def chunk_document(document: dict, size: int = settings.chunk_tokens, overlap: int = settings.overlap_tokens,
                   count: Callable = count_tokens) -> list[dict]:
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError("Need size > 0 and 0 <= overlap < size")

    title = PurePosixPath(document["source"]).stem
    parts: list[tuple[str, str]] = []                           # (section, content)

    for path, body in split_sections(document["text"]):
        section = " > ".join(path)
        limit = size - count(f"Document: {title}\nSection: {section}\n\n")
        if limit <= 0:
            raise ValueError(f"Chunk size too small for headings in {document['source']}")
        blocks = [p for b in re.split(r"\n{2,}", body) for p in split_block(b, limit, count)]

        for content in pack(blocks, limit, overlap, count, "\n\n"):
            # fold a tiny section into the previous chunk when it fits
            if parts and count(content) < SMALL_TOKENS:
                last_section, last = parts[-1]
                merged = f"{last}\n\n{section}\n{content}"
                if count(f"Document: {title}\nSection: {last_section}\n\n{merged}") <= size:
                    parts[-1] = (last_section, merged)
                    continue
            parts.append((section, content))

    chunks = []
    for index, (section, content) in enumerate(parts):
        text = f"Document: {title}\nSection: {section}\n\n{content}"
        key = f"{document['source']}:{index}:{text}"
        chunks.append({
            "id": hashlib.sha256(key.encode("utf-8")).hexdigest(),
            "text": text,
            "source": document["source"],
            "type": document["type"],
            "section": section,
            "chunk_index": index,
        })
    return chunks