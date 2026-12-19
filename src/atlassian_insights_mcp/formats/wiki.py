"""Markdown -> Jira wiki markup (accepted by Jira REST v2 on Cloud and Data Center).

Supports headings, bold/italic/strike, inline code, links, images, nested lists, tables,
fenced code ({code:lang}), quotes, GitHub-style alerts as panels ({info}, {warning}, ...)
and rules. Wiki-markup characters in plain text (`{`, `[`) are escaped.
"""

from __future__ import annotations

import re

from markdown_it import MarkdownIt
from markdown_it.token import Token

_ALERT_RX = re.compile(r"^\[!(NOTE|INFO|TIP|WARNING|CAUTION|IMPORTANT)\]\s*", re.IGNORECASE)
_PANEL = {"note": "info", "info": "info", "important": "note", "tip": "tip",
          "warning": "warning", "caution": "warning"}
_ESCAPE_RX = re.compile(r"([{}\[\]])")

_MD = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])


def _text(s: str) -> str:
    return _ESCAPE_RX.sub(r"\\\1", s)


def _inline(children: list[Token] | None, in_table: bool = False) -> str:
    out: list[str] = []
    link_stack: list[str] = []
    for t in children or []:
        typ = t.type
        if typ == "text":
            text = _text(t.content)
            out.append(text.replace("|", "\\|") if in_table else text)
        elif typ == "strong_open" or typ == "strong_close":
            out.append("*")
        elif typ == "em_open" or typ == "em_close":
            out.append("_")
        elif typ == "s_open" or typ == "s_close":
            out.append("-")
        elif typ == "code_inline":
            out.append("{{" + t.content + "}}")
        elif typ == "softbreak":
            out.append(" " if in_table else "\n")
        elif typ == "hardbreak":
            out.append(" " if in_table else "\\\\\n")
        elif typ == "link_open":
            link_stack.append(t.attrGet("href") or "")
            out.append("[")
        elif typ == "link_close":
            href = link_stack.pop() if link_stack else ""
            out.append(f"|{href}]")
        elif typ == "image":
            out.append(f"!{t.attrGet('src')}!")
        else:
            out.append(_text(t.content))
    return "".join(out)


def markdown_to_wiki(markdown: str) -> str:
    tokens = _MD.parse(markdown)
    out: list[str] = []
    lists: list[str] = []  # stack of "*" / "#"
    row: list[str] = []
    in_head = False
    quote_stack: list[str] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        typ = t.type
        if typ == "heading_open":
            out.append(f"{t.tag}. {_inline(tokens[i + 1].children)}\n\n")
            i += 3
            continue
        if typ == "paragraph_open":
            inline = tokens[i + 1]
            if not lists:
                if inline.content.strip().upper() == "[TOC]":
                    out.append("{toc}\n\n")
                    i += 3
                    continue
                out.append(_inline(inline.children) + "\n\n")
            else:
                text = _inline(inline.children)
                if out and out[-1] == "".join(lists) + " ":  # first paragraph of the item
                    out.append(text)
                else:  # wiki list items hold one paragraph: join the next with a line break
                    out.append(" \\\\ " + text)
            i += 3
            continue
        if typ in ("bullet_list_open", "ordered_list_open"):
            lists.append("*" if typ == "bullet_list_open" else "#")
        elif typ in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
            if not lists:
                out.append("\n")
        elif typ == "list_item_open":
            if out and not out[-1].endswith("\n"):
                out.append("\n")
            out.append("".join(lists) + " ")
        elif typ == "list_item_close":
            if out and not out[-1].endswith("\n"):
                out.append("\n")
        elif typ in ("fence", "code_block"):
            lang = t.info.strip().split(" ")[0] if typ == "fence" else ""
            open_tag = f"{{code:{lang}}}" if lang else "{code}"
            out.append(f"{open_tag}\n{t.content.rstrip()}\n{{code}}\n\n")
        elif typ == "blockquote_open":
            panel = "quote"
            nxt = tokens[i + 2] if i + 2 < len(tokens) else None
            if nxt is not None and nxt.type == "inline":
                m = _ALERT_RX.match(nxt.content)
                if m:
                    panel = _PANEL[m.group(1).lower()]
                    nxt.content = nxt.content[m.end():]
                    if nxt.children:
                        nxt.children[0].content = _ALERT_RX.sub("", nxt.children[0].content, 1)
                        if not nxt.children[0].content and len(nxt.children) > 1 and \
                                nxt.children[1].type in ("softbreak", "hardbreak"):
                            nxt.children = nxt.children[2:]
            quote_stack.append(panel)
            out.append(f"{{{panel}}}\n")
        elif typ == "blockquote_close":
            if out:
                out[-1] = out[-1].rstrip("\n") + "\n"
            out.append(f"{{{quote_stack.pop()}}}\n\n")
        elif typ == "hr":
            out.append("----\n\n")
        elif typ == "thead_open":
            in_head = True
        elif typ == "thead_close":
            in_head = False
        elif typ == "tr_open":
            row = []
        elif typ in ("th_open", "td_open"):
            row.append(_inline(tokens[i + 1].children, in_table=True).strip() or " ")
            i += 3
            continue
        elif typ == "tr_close":
            sep = "||" if in_head else "|"
            out.append(sep + sep.join(row) + sep + "\n")
        elif typ == "table_close":
            out.append("\n")
        i += 1
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()
