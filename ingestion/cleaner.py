"""Stages 1-3: encoding, noise and boilerplate."""

import re
import unicodedata
from collections import Counter

import ftfy

INVISIBLE = re.compile("[\u00ad\u200b\u2060\ufeff]")      # soft hyphen, zero-width, BOM
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")         # keeps tab and newline
TRAILING_SPACE = re.compile(r"[ \t]+$", re.MULTILINE)
BLANK_LINES = re.compile(r"\n{3,}")
EDGE_LINES = 3


def clean_text(text: str) -> str:
    text = ftfy.fix_text(text, uncurl_quotes=False)        # repairs mojibake
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    text = text.replace("\u00a0", " ")
    text = CONTROL.sub("", INVISIBLE.sub("", text))
    text = TRAILING_SPACE.sub("", text)
    return BLANK_LINES.sub("\n\n", text).strip("\n")


def _edges(text: str) -> set[str]:
    """Lines near the top or bottom, ignoring headings and tables."""
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    edges = lines[:EDGE_LINES] + lines[-EDGE_LINES:]
    return {line for line in edges if not line.startswith(("#", "|", "-", "*"))}


def find_boilerplate(documents: list[dict], min_docs: int = 5, share: float = 0.6) -> dict:
    """Edge lines repeated across most documents of the same type."""
    groups: dict[str, list[str]] = {}
    for doc in documents:
        groups.setdefault(doc["type"], []).append(doc["text"])

    found = {}
    for kind, texts in groups.items():
        if len(texts) < min_docs:
            continue
        counts = Counter(line for text in texts for line in _edges(text))
        found[kind] = {line for line, n in counts.items() if n / len(texts) >= share}
    return found


def remove_boilerplate(text: str, boilerplate: set[str]) -> str:
    remove = boilerplate & _edges(text)
    kept = [line for line in text.split("\n") if line.strip() not in remove]
    return BLANK_LINES.sub("\n\n", "\n".join(kept)).strip("\n")