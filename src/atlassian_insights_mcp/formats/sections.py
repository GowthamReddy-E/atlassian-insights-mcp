"""Heading-based section edits on Confluence storage XHTML, done on the raw string.

Only the targeted section changes; every other byte of the page (macros, layouts, mentions the
Markdown converter does not understand) is kept exactly as it was.

A section is a heading plus everything after it up to the next heading of the same or a higher
level *in the same container* (headings inside a layout cell or panel stay inside it).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape

_TOKEN_RX = re.compile(
    r"<!\[CDATA\[.*?\]\]>|<!--.*?-->|<(/?)([A-Za-z][\w:.-]*)(?:\s[^>]*?)?(/?)>", re.S
)
_TAG_RX = re.compile(r"<[^>]+>")
_HEADING_RX = re.compile(r"h([1-6])$", re.IGNORECASE)


@dataclass
class Heading:
    level: int
    text: str
    start: int  # offset of "<hN"
    body_start: int  # offset just after "</hN>"
    end: int  # end of the section (exclusive)


def _scan(storage: str) -> list[Heading]:
    stack: list[tuple[str, int]] = [("#root", 0)]
    next_id = 1
    heads: list[tuple[Heading, int]] = []  # (heading, parent element id)
    open_heading: tuple[int, int, int, int] | None = None  # level, start, inner_start, parent
    closes: dict[int, int] = {0: len(storage)}
    for m in _TOKEN_RX.finditer(storage):
        if m.group(2) is None:  # CDATA or comment
            continue
        closing, name, selfclose = m.group(1) == "/", m.group(2).lower(), m.group(3) == "/"
        hm = _HEADING_RX.match(name)
        if closing:
            if hm and open_heading and int(hm.group(1)) == open_heading[0]:
                level, start, inner_start, parent = open_heading
                text = unescape(_TAG_RX.sub("", storage[inner_start:m.start()])).strip()
                heads.append((Heading(level, " ".join(text.split()), start, m.end(),
                                      len(storage)), parent))
                open_heading = None
            # pop to the matching element (tolerates slightly unbalanced markup)
            for depth in range(len(stack) - 1, 0, -1):
                if stack[depth][0] == name:
                    for _, el_id in stack[depth:]:
                        closes[el_id] = m.start()
                    del stack[depth:]
                    break
            continue
        if selfclose:
            continue
        if hm and open_heading is None:
            open_heading = (int(hm.group(1)), m.start(), m.end(), stack[-1][1])
        stack.append((name, next_id))
        next_id += 1
    for _, el_id in stack[1:]:
        closes[el_id] = len(storage)
    out: list[Heading] = []
    for i, (h, parent) in enumerate(heads):
        end = closes.get(parent, len(storage))
        for h2, parent2 in heads[i + 1:]:
            if parent2 == parent and h2.level <= h.level:
                end = min(end, h2.start)
                break
        h.end = end
        out.append(h)
    return out


def outline(storage: str) -> list[dict]:
    return [{"level": h.level, "heading": h.text} for h in _scan(storage or "")]


def _norm(s: str) -> str:
    return " ".join(s.lower().split()).strip(" #:")


def find_section(storage: str, heading: str) -> Heading | None:
    """Exact (case/space-insensitive) heading match first, then a unique prefix match."""
    heads = _scan(storage or "")
    want = _norm(heading)
    exact = [h for h in heads if _norm(h.text) == want]
    if exact:
        return exact[0]
    prefix = [h for h in heads if _norm(h.text).startswith(want)]
    return prefix[0] if len(prefix) == 1 else None


def edit_section(storage: str, heading: str, new_storage: str, mode: str = "replace") -> str:
    """Return the page with one section changed. mode: replace (keep the heading, swap its
    content), append (add at the end of the section), prepend (right after the heading),
    delete (remove heading and content). Raises KeyError if the heading is not found."""
    h = find_section(storage, heading)
    if h is None:
        raise KeyError(heading)
    if mode == "replace":
        return storage[:h.body_start] + new_storage + storage[h.end:]
    if mode == "append":
        return storage[:h.end] + new_storage + storage[h.end:]
    if mode == "prepend":
        return storage[:h.body_start] + new_storage + storage[h.body_start:]
    if mode == "delete":
        return storage[:h.start] + storage[h.end:]
    raise ValueError(f"unknown mode {mode!r}")


def section_storage(storage: str, heading: str) -> str | None:
    h = find_section(storage, heading)
    return None if h is None else storage[h.start:h.end]
