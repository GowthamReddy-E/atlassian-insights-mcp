"""HTML / Confluence storage format -> Markdown, for showing pages and Jira text to the model.

Handles Confluence macros (code, panels, toc, status, jira, expand, tasks), page links and
images, and Jira's rendered HTML. Macros without a Markdown equivalent become `[macro: name]`
so the model knows something is there. This direction is for *reading* only: section edits work
on the storage XHTML directly (see `sections.py`), so nothing is lost when a page is updated.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, CData, Comment, NavigableString, Tag

_BLOCK = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "pre", "blockquote",
          "table", "hr", "ac:layout", "ac:layout-section", "ac:layout-cell", "ac:task-list",
          "section", "article", "dl", "ac:rich-text-body"}
_INLINE_MACROS = {"status", "jira", "anchor"}
_PANELS = {"info": "INFO", "note": "IMPORTANT", "tip": "TIP", "warning": "WARNING",
           "panel": "NOTE"}
_WRAPPERS = {"expand", "excerpt", "section", "column", "details", "ui-expand", "div"}
_WS = re.compile(r"\s+")


def _param(macro: Tag, name: str) -> str:
    for p in macro.find_all("ac:parameter", recursive=False):
        if p.get("ac:name") == name:
            return p.get_text().strip()
    return ""


def _child(tag: Tag, name: str) -> Tag | None:
    return tag.find(name, recursive=False)


def _is_block(node) -> bool:
    if not isinstance(node, Tag):
        return False
    if node.name == "ac:structured-macro":
        return node.get("ac:name") not in _INLINE_MACROS
    return node.name in _BLOCK


# ---- inline ---------------------------------------------------------------------------------

def _inline(nodes) -> str:
    out = []
    for n in nodes:
        if isinstance(n, Comment):
            continue
        if isinstance(n, NavigableString):
            out.append(_WS.sub(" ", str(n)))
        elif isinstance(n, Tag):
            out.append(_inline_tag(n))
    return "".join(out)


def _wrap(mark: str, inner: str) -> str:
    stripped = inner.strip()
    if not stripped:
        return inner
    lead = " " if inner[:1].isspace() else ""
    trail = " " if inner[-1:].isspace() else ""
    return f"{lead}{mark}{stripped}{mark}{trail}"


def _inline_tag(t: Tag) -> str:
    name = t.name
    if name in ("strong", "b"):
        return _wrap("**", _inline(t.contents))
    if name in ("em", "i", "cite"):
        return _wrap("*", _inline(t.contents))
    if name in ("del", "s", "strike"):
        return _wrap("~~", _inline(t.contents))
    if name in ("code", "tt", "kbd"):
        text = t.get_text()
        return f"``{text}``" if "`" in text else f"`{text}`"
    if name == "br":
        return "  \n"
    if name == "a":
        text = _inline(t.contents).strip()
        href = t.get("href", "")
        if not href:
            return text
        return f"[{text or href}]({href})"
    if name in ("img",):
        return f"![{t.get('alt', '')}]({t.get('src', '')})"
    if name == "time":
        return t.get("datetime", "") or t.get_text()
    if name == "ac:link":
        return _ac_link(t)
    if name == "ac:image":
        return _ac_image(t)
    if name == "ac:emoticon":
        return f":{t.get('ac:name', '')}:"
    if name == "ac:structured-macro":
        return _inline_macro(t)
    if name in ("ac:placeholder", "ac:parameter"):
        return ""
    if name == "ri:user":
        return "@user"
    if _is_block(t):  # a block nested inside an inline context, e.g. <p> inside <td>
        return " " + _inline(t.contents).strip() + " "
    return _inline(t.contents)


def _ac_link(t: Tag) -> str:
    body = _child(t, "ac:plain-text-link-body") or _child(t, "ac:link-body")
    text = body.get_text().strip() if body else ""
    page = _child(t, "ri:page")
    if page is not None:
        title = page.get("ri:content-title", "")
        return f"[[{title}|{text}]]" if text and text != title else f"[[{title}]]"
    att = _child(t, "ri:attachment")
    if att is not None:
        return text or f"attachment:{att.get('ri:filename', '')}"
    if _child(t, "ri:user") is not None:
        return text or "@user"
    url = _child(t, "ri:url")
    if url is not None:
        return f"[{text or url.get('ri:value', '')}]({url.get('ri:value', '')})"
    return text or (f"#{t['ac:anchor']}" if t.get("ac:anchor") else "")


def _ac_image(t: Tag) -> str:
    alt = t.get("ac:alt", "") or t.get("ac:title", "")
    url = _child(t, "ri:url")
    if url is not None:
        return f"![{alt}]({url.get('ri:value', '')})"
    att = _child(t, "ri:attachment")
    if att is not None:
        return f"![{alt}](attachment:{att.get('ri:filename', '')})"
    return f"![{alt}]()"


def _inline_macro(t: Tag) -> str:
    name = t.get("ac:name")
    if name == "status":
        color = _param(t, "colour") or _param(t, "color")
        title = _param(t, "title")
        return f"{{status:{title}|{color.lower()}}}" if color else f"{{status:{title}}}"
    if name == "jira":
        return _param(t, "key") or "[jira issues]"
    if name == "anchor":
        return ""
    return f"[macro: {name}]"


# ---- blocks ---------------------------------------------------------------------------------

def _blocks(nodes, sep: str = "\n\n") -> str:
    out: list[str] = []
    run: list = []

    def flush() -> None:
        text = _inline(run).strip()
        if text:
            out.append(text)
        run.clear()

    for n in nodes:
        if _is_block(n):
            flush()
            block = _block(n)
            if block.strip():
                out.append(block.rstrip())
        else:
            run.append(n)
    flush()
    return sep.join(out)


def _fence(code: str, lang: str = "") -> str:
    ticks = "````" if "```" in code else "```"
    return f"{ticks}{lang}\n{code.rstrip()}\n{ticks}"


def _quote(text: str, prefix: str = "") -> str:
    lines = ([prefix] if prefix else []) + text.split("\n")
    return "\n".join(f"> {line}".rstrip() for line in lines)


def _block(t: Tag) -> str:
    name = t.name
    if re.fullmatch(r"h[1-6]", name):
        return "#" * int(name[1]) + " " + _inline(t.contents).strip()
    if name == "p":
        return _inline(t.contents).strip()
    if name == "hr":
        return "---"
    if name == "pre":
        lang = next((c[5:] for c in t.get("class", []) if c.startswith("code-")), "")
        return _fence(t.get_text(), lang)
    if name == "blockquote":
        return _quote(_blocks(t.contents))
    if name in ("ul", "ol"):
        return _list(t)
    if name == "table":
        return _table(t)
    if name == "ac:task-list":
        return _tasks(t)
    if name == "ac:structured-macro":
        return _block_macro(t)
    return _blocks(t.contents)


def _block_macro(t: Tag) -> str:
    name = t.get("ac:name", "")
    if name in ("code", "noformat"):
        body = _child(t, "ac:plain-text-body")
        return _fence(body.get_text() if body else "", _param(t, "language"))
    rich = _child(t, "ac:rich-text-body")
    if name in _PANELS:
        title = _param(t, "title")
        inner = _blocks(rich.contents) if rich else ""
        if title:
            inner = f"**{title}**\n\n{inner}" if inner else f"**{title}**"
        return _quote(inner, f"[!{_PANELS[name]}]")
    if name == "toc":
        return "[TOC]"
    if name in _WRAPPERS:
        inner = _blocks(rich.contents) if rich else ""
        title = _param(t, "title")
        return f"**{title}**\n\n{inner}" if title and name == "expand" else inner
    if name in ("jira", "status"):
        return _inline_macro(t)
    return f"[macro: {name}]"


def _list(t: Tag) -> str:
    lines: list[str] = []
    ordered = t.name == "ol"
    start = int(t.get("start", 1) or 1)
    for i, li in enumerate(t.find_all("li", recursive=False)):
        marker = f"{start + i}. " if ordered else "- "
        loose = li.find("p", recursive=False) is not None
        body = _blocks(li.contents, "\n\n" if loose else "\n")
        pad = " " * len(marker)
        sub = body.split("\n")
        lines.append(marker + sub[0])
        lines += [(pad + s) if s else "" for s in sub[1:]]
    return "\n".join(lines)


def _tasks(t: Tag) -> str:
    lines = []
    for task in t.find_all("ac:task", recursive=False):
        status = _child(task, "ac:task-status")
        done = status is not None and status.get_text().strip() == "complete"
        body = _child(task, "ac:task-body")
        text = _inline(body.contents).strip() if body else ""
        lines.append(f"- [{'x' if done else ' '}] {text}")
    return "\n".join(lines)


def _cell(c: Tag) -> str:
    return _inline(c.contents).strip().replace("\n", " ").replace("|", "\\|")


def _table(t: Tag) -> str:
    rows = [tr for tr in t.find_all("tr") if tr.find_parent("table") is t]
    grid = [[_cell(c) for c in tr.find_all(["th", "td"], recursive=False)] for tr in rows]
    grid = [r for r in grid if r]
    if not grid:
        return ""
    width = max(len(r) for r in grid)
    grid = [r + [""] * (width - len(r)) for r in grid]
    lines = ["| " + " | ".join(grid[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in grid[1:]]
    return "\n".join(lines)


def to_markdown(html: str | None) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for c in soup.find_all(string=lambda s: isinstance(s, CData)):
        c.replace_with(NavigableString(str(c)))
    text = _blocks(soup.contents)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
