"""Markdown -> Confluence storage format (XHTML + `ac:` macros).

Supported beyond CommonMark: GFM tables and ~~strikethrough~~, fenced code with a language
(code macro), GitHub-style alerts as panels (`> [!NOTE]`, `[!INFO]`, `[!TIP]`, `[!WARNING]`,
`[!CAUTION]`), a `[TOC]` paragraph (table-of-contents macro), `[[Page Title]]` page links,
and `{status:Text|color}` lozenges. Raw HTML in the Markdown is escaped, never passed through.
"""

from __future__ import annotations

import re
from html import escape

from markdown_it import MarkdownIt
from markdown_it.token import Token

_ALERT_RX = re.compile(r"^\[!(NOTE|INFO|TIP|WARNING|CAUTION|IMPORTANT)\]\s*", re.IGNORECASE)
# GitHub alert -> Confluence panel macro (Confluence: info=blue, note=yellow, tip=green,
# warning=red).
_PANEL = {"note": "info", "info": "info", "important": "note", "tip": "tip",
          "warning": "warning", "caution": "warning"}
_STATUS_RX = re.compile(r"\{status:([^|}]+)(?:\|(\w+))?\}")
_PAGE_LINK_RX = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
_STATUS_COLORS = {"grey", "red", "yellow", "green", "blue", "purple"}


def _cdata(text: str) -> str:
    return "<![CDATA[" + text.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def _code_macro(code: str, language: str = "") -> str:
    lang = f'<ac:parameter ac:name="language">{escape(language)}</ac:parameter>' if language else ""
    return (f'<ac:structured-macro ac:name="code">{lang}'
            f"<ac:plain-text-body>{_cdata(code)}</ac:plain-text-body></ac:structured-macro>")


def _status_macro(m: re.Match) -> str:
    color = (m.group(2) or "grey").lower()
    color = color.capitalize() if color in _STATUS_COLORS else "Grey"
    return (f'<ac:structured-macro ac:name="status">'
            f'<ac:parameter ac:name="colour">{color}</ac:parameter>'
            f'<ac:parameter ac:name="title">{m.group(1).strip()}</ac:parameter>'
            f"</ac:structured-macro>")


def _page_link(m: re.Match) -> str:
    title, text = m.group(1).strip(), (m.group(2) or "").strip()
    body = f"<ac:plain-text-link-body>{_cdata(text)}</ac:plain-text-link-body>" if text else ""
    return f'<ac:link><ri:page ri:content-title="{title}" />{body}</ac:link>'


def _build() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": False, "xhtmlOut": True, "linkify": False})
    md.enable(["table", "strikethrough"])

    def alerts(state) -> None:
        """Turn `> [!NOTE] ...` blockquotes into panel macros."""
        tokens: list[Token] = state.tokens
        for i, tok in enumerate(tokens):
            if tok.type != "blockquote_open" or i + 2 >= len(tokens):
                continue
            inline = tokens[i + 2]
            if tokens[i + 1].type != "paragraph_open" or inline.type != "inline":
                continue
            m = _ALERT_RX.match(inline.content)
            if not m:
                continue
            tok.meta["panel"] = _PANEL[m.group(1).lower()]
            inline.content = inline.content[m.end():]
            if inline.children:
                first = inline.children[0]
                first.content = _ALERT_RX.sub("", first.content, count=1)
                # "[!NOTE]\nText": drop the now-empty first line break
                if not first.content and len(inline.children) > 1 and inline.children[1].type in (
                    "softbreak", "hardbreak"
                ):
                    inline.children = inline.children[2:]
            depth = 0
            for close in tokens[i + 1:]:
                if close.type == "blockquote_open":
                    depth += 1
                elif close.type == "blockquote_close":
                    if depth == 0:
                        close.meta["panel"] = tok.meta["panel"]
                        break
                    depth -= 1

    md.core.ruler.push("confluence_alerts", alerts)

    def fence(self, tokens, idx, options, env):
        tok = tokens[idx]
        return _code_macro(tok.content.rstrip("\n"), tok.info.strip().split(" ")[0])

    def code_block(self, tokens, idx, options, env):
        return _code_macro(tokens[idx].content.rstrip("\n"))

    def blockquote_open(self, tokens, idx, options, env):
        panel = tokens[idx].meta.get("panel")
        if panel:
            return f'<ac:structured-macro ac:name="{panel}"><ac:rich-text-body>'
        return "<blockquote>"

    def blockquote_close(self, tokens, idx, options, env):
        return ("</ac:rich-text-body></ac:structured-macro>"
                if tokens[idx].meta.get("panel") else "</blockquote>")

    md.add_render_rule("fence", fence)
    md.add_render_rule("code_block", code_block)
    md.add_render_rule("blockquote_open", blockquote_open)
    md.add_render_rule("blockquote_close", blockquote_close)
    return md


_MD = _build()
_TOC_RX = re.compile(r"<p>\[TOC\]</p>", re.IGNORECASE)
_IMG_RX = re.compile(r'<img src="([^"]*)" alt="([^"]*)"(?: title="[^"]*")? />')
_CODE_RX = re.compile(r"(<code>.*?</code>|<ac:plain-text-body>.*?</ac:plain-text-body>)", re.S)


def _inline_macros(html: str) -> str:
    """Apply `{status:...}` and `[[Page]]` outside code spans / code macros."""
    parts = _CODE_RX.split(html)
    for i in range(0, len(parts), 2):
        parts[i] = _PAGE_LINK_RX.sub(_page_link, _STATUS_RX.sub(_status_macro, parts[i]))
    return "".join(parts)


def markdown_to_storage(markdown: str) -> str:
    html = _MD.render(markdown)
    html = _TOC_RX.sub('<ac:structured-macro ac:name="toc" />', html)
    html = _IMG_RX.sub(r'<ac:image ac:alt="\2"><ri:url ri:value="\1" /></ac:image>', html)
    html = _inline_macros(html)
    # Confluence storage is XHTML: only XML's predefined entities are allowed.
    return html.replace("&#39;", "&apos;").strip()
