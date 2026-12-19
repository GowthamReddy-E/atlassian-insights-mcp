"""Markdown <-> Confluence storage, Markdown -> Jira wiki, and section edits."""

from atlassian_insights_mcp.formats.sections import edit_section, outline, section_storage
from atlassian_insights_mcp.formats.storage import markdown_to_storage as m2s
from atlassian_insights_mcp.formats.to_markdown import to_markdown as s2m
from atlassian_insights_mcp.formats.wiki import markdown_to_wiki as m2w

DOC = """# Design

[TOC]

Text with **bold**, *it*, `code {status:x}`, ~~old~~, [link](https://x.io),
[[Other Page|see here]] and {status:In Progress|blue}.

> [!WARNING]
> Be careful

> plain quote

```python
print("]]>")
```

| A | B |
|---|---|
| 1 | x \\| y |

- one
  - nested
- two

1. first
2. second

![diagram](https://x.io/a.png)

<b>not html</b> & done
"""


def test_markdown_to_storage_macros():
    s = m2s(DOC)
    assert '<ac:structured-macro ac:name="toc" />' in s
    assert '<ac:structured-macro ac:name="warning"><ac:rich-text-body><p>Be careful</p>' in s
    assert "<blockquote><p>plain quote</p>" in s
    assert ('<ac:structured-macro ac:name="code"><ac:parameter ac:name="language">python'
            '</ac:parameter><ac:plain-text-body><![CDATA[print("]]]]><![CDATA[>")]]>') in s
    assert '<ri:page ri:content-title="Other Page" />' in s
    assert '<ac:parameter ac:name="colour">Blue</ac:parameter>' in s
    assert "<code>code {status:x}</code>" in s  # no macros inside code
    assert '<ac:image ac:alt="diagram"><ri:url ri:value="https://x.io/a.png" /></ac:image>' in s
    assert "&lt;b&gt;not html&lt;/b&gt; &amp; done" in s  # raw HTML is escaped


def test_storage_round_trip_is_stable():
    md = s2m(m2s(DOC))
    assert md == s2m(m2s(md))
    for part in ("[TOC]", "> [!WARNING]\n> Be careful", "```python\nprint(\"]]>\")\n```",
                 "| 1 | x \\| y |", "- one\n  - nested\n- two", "1. first\n2. second",
                 "[[Other Page|see here]]", "{status:In Progress|blue}",
                 "![diagram](https://x.io/a.png)", "~~old~~"):
        assert part in md, part


def test_storage_to_markdown_confluence_specials():
    storage = (
        '<ac:layout><ac:layout-section><ac:layout-cell><h2>Tasks</h2>'
        '<ac:task-list><ac:task><ac:task-status>complete</ac:task-status>'
        '<ac:task-body>Ship it</ac:task-body></ac:task><ac:task><ac:task-status>incomplete'
        '</ac:task-status><ac:task-body>Docs</ac:task-body></ac:task></ac:task-list>'
        '<p>See <ac:structured-macro ac:name="jira"><ac:parameter ac:name="key">PLAT-7'
        '</ac:parameter></ac:structured-macro> and <ac:link><ri:user ri:account-id="1" />'
        '</ac:link></p><ac:structured-macro ac:name="gliffy" /></ac:layout-cell>'
        '</ac:layout-section></ac:layout>'
    )
    md = s2m(storage)
    assert "## Tasks" in md
    assert "- [x] Ship it\n- [ ] Docs" in md
    assert "See PLAT-7 and @user" in md
    assert "[macro: gliffy]" in md


def test_jira_rendered_html_to_markdown():
    html = ('<p>Steps:</p><ol><li>Open</li><li>Click <b>Go</b></li></ol>'
            '<div class="code panel"><div class="codeContent panelContent">'
            '<pre class="code-java">int x = 1;</pre></div></div>')
    assert s2m(html) == "Steps:\n\n1. Open\n2. Click **Go**\n\n```java\nint x = 1;\n```"


def test_markdown_to_wiki():
    wiki = m2w("""## Steps

1. Open **login** with `user=admin`
2. Click [Submit](https://x.io)
   - nested *note*

> [!WARNING]
> Data loss {maybe} [x]

```java
int x = 1;
```

| Env | Result |
|-----|--------|
| prod | ~~ok~~ fail |

---
Done.""")
    assert wiki == """h2. Steps

# Open *login* with {{user=admin}}
# Click [Submit|https://x.io]
#* nested _note_

{warning}
Data loss \\{maybe\\} \\[x\\]
{warning}

{code:java}
int x = 1;
{code}

||Env||Result||
|prod|-ok- fail|

----

Done."""


PAGE = ('<h1>Title</h1><p>intro</p><h2>Goals</h2><p>g1</p>'
        '<ac:structured-macro ac:name="code"><ac:plain-text-body><![CDATA[<h2>fake</h2>]]>'
        '</ac:plain-text-body></ac:structured-macro><h3>Sub</h3><p>s</p>'
        '<h2>Risks &amp; Issues</h2><p>r</p>'
        '<ac:layout><ac:layout-section><ac:layout-cell><h2>Cell</h2><p>c</p></ac:layout-cell>'
        '<ac:layout-cell><p>other</p></ac:layout-cell></ac:layout-section></ac:layout>')


def test_outline_ignores_headings_inside_code():
    assert [h["heading"] for h in outline(PAGE)] == ["Title", "Goals", "Sub", "Risks & Issues",
                                                      "Cell"]


def test_edit_section_replace_keeps_everything_else():
    out = edit_section(PAGE, "goals", "<p>NEW</p>")
    assert out == PAGE.replace(PAGE[PAGE.index("<p>g1</p>"):PAGE.index("<h2>Risks")],
                               "<p>NEW</p>")


def test_edit_section_stays_inside_its_container():
    out = edit_section(PAGE, "Cell", "<p>X</p>")
    assert "<h2>Cell</h2><p>X</p></ac:layout-cell><ac:layout-cell><p>other</p>" in out


def test_edit_section_modes_and_lookup():
    assert "<h2>Goals</h2><p>first</p><p>g1</p>" in edit_section(PAGE, "Goals", "<p>first</p>",
                                                                "prepend")
    assert "Sub" not in s2m(edit_section(PAGE, "sub", "", "delete"))
    assert section_storage(PAGE, "risks") == "<h2>Risks &amp; Issues</h2><p>r</p>" + PAGE[
        PAGE.index("<ac:layout>"):]
    try:
        edit_section(PAGE, "missing", "")
    except KeyError:
        pass
    else:
        raise AssertionError("expected KeyError")
