"""
ops_platform_help_center/tools/md_to_html.py
=============================================
Small, dependency-free Markdown -> HTML converter, purpose-built for this
help center's content/ pages. Not a general-purpose Markdown engine — it
supports exactly the subset used across content/*.md:

  - YAML-lite frontmatter (---\\nkey: value\\n---) for title/category/order
  - # / ## / ### / #### headings
  - paragraphs
  - **bold**, *italic*, `inline code`
  - [text](url) links, ![alt](src) images
  - unordered (-) and ordered (1.) lists, one level deep
  - pipe tables ( | a | b | \\n |---|---| \\n | 1 | 2 | )
  - fenced code blocks ``` (rendered as <pre><code>)
  - a custom ```workflow fenced block: each line "N. Step label" becomes a
    numbered step in a CSS "stepper" component (no JS/diagram dependency)
  - blank-line-separated paragraphs

Usage: parse_frontmatter(text) -> (meta_dict, body_text)
       render(body_text) -> html_string
"""

import re

_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")
_ORDERED_ITEM_RE = re.compile(r"^\d+\.\s+(.*)$")
_UNORDERED_ITEM_RE = re.compile(r"^[-*]\s+(.*)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_WORKFLOW_STEP_RE = re.compile(r"^\d+\.\s+(.*)$")


def parse_frontmatter(text):
    """Split a leading '---\\n...\\n---' block into a dict, return (meta, rest)."""
    meta = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            block = text[3:end].strip("\n")
            rest = text[end + 4:]
            if rest.startswith("\n"):
                rest = rest[1:]
            for line in block.splitlines():
                if ":" in line:
                    key, _, value = line.partition(":")
                    meta[key.strip()] = value.strip()
            return meta, rest
    return meta, text


def _inline(text):
    """Bold, italic, inline code, links, images — applied in a safe order."""
    # Escape raw HTML metacharacters first (e.g. a literal "<module>" placeholder
    # in prose must not be parsed as a tag) — every substitution below inserts
    # real HTML tags *after* this point, so they're never touched by it.
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # Images first (so their alt text isn't mistaken for a link)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r'<img src="\2" alt="\1" loading="lazy">', text)
    # Links
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    # Inline code (before bold/italic so markup inside backticks isn't touched)
    parts = text.split("`")
    for i in range(1, len(parts), 2):
        parts[i] = "<code>" + parts[i] + "</code>"
    text = "".join(parts) if len(parts) > 1 else text
    # Bold then italic
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    return text


def _render_table(lines):
    header = [c.strip() for c in lines[0].strip().strip("|").split("|")]
    rows = []
    for line in lines[2:]:
        rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    html = ['<div class="table-wrap"><table>', "<thead><tr>"]
    for h in header:
        html.append(f"<th>{_inline(h)}</th>")
    html.append("</tr></thead><tbody>")
    for row in rows:
        html.append("<tr>")
        for cell in row:
            html.append(f"<td>{_inline(cell)}</td>")
        html.append("</tr>")
    html.append("</tbody></table></div>")
    return "".join(html)


def _render_workflow(lines):
    steps = []
    for line in lines:
        m = _WORKFLOW_STEP_RE.match(line.strip())
        if m:
            steps.append(m.group(1))
    html = ['<ol class="stepper">']
    for step in steps:
        html.append(f'<li><span class="stepper-dot"></span><span class="stepper-label">{_inline(step)}</span></li>')
    html.append("</ol>")
    return "".join(html)


def render(text):
    lines = text.splitlines()
    html = []
    i = 0
    n = len(lines)

    def flush_paragraph(buf):
        if buf:
            html.append(f"<p>{_inline(' '.join(buf).strip())}</p>")
            buf.clear()

    para_buf = []

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Fenced code / workflow blocks
        if stripped.startswith("```"):
            flush_paragraph(para_buf)
            lang = stripped[3:].strip()
            block_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                block_lines.append(lines[i])
                i += 1
            i += 1  # skip closing fence
            if lang == "workflow":
                html.append(_render_workflow(block_lines))
            else:
                escaped = (
                    "\n".join(block_lines)
                    .replace("&", "&amp;")
                    .replace("<", "&lt;")
                    .replace(">", "&gt;")
                )
                cls = f' class="language-{lang}"' if lang else ""
                html.append(f"<pre><code{cls}>{escaped}</code></pre>")
            continue

        # Headings
        m = _HEADING_RE.match(line)
        if m:
            flush_paragraph(para_buf)
            level = len(m.group(1))
            content = _inline(m.group(2).strip())
            slug = re.sub(r"[^a-z0-9]+", "-", content.lower()).strip("-")
            slug = re.sub(r"<[^>]+>", "", slug)
            html.append(f'<h{level} id="{slug}">{content}</h{level}>')
            i += 1
            continue

        # Tables
        if "|" in line and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1]):
            flush_paragraph(para_buf)
            table_lines = [line, lines[i + 1]]
            j = i + 2
            while j < n and "|" in lines[j] and lines[j].strip():
                table_lines.append(lines[j])
                j += 1
            html.append(_render_table(table_lines))
            i = j
            continue

        # Ordered / unordered lists — a wrapped continuation line (no marker,
        # not blank, not a new block) keeps appending to the current item so
        # hand-wrapped source paragraphs inside a bullet render as one <li>.
        is_ordered = _ORDERED_ITEM_RE.match(stripped)
        is_unordered = _UNORDERED_ITEM_RE.match(stripped)
        if is_ordered or is_unordered:
            item_re = _ORDERED_ITEM_RE if is_ordered else _UNORDERED_ITEM_RE
            flush_paragraph(para_buf)
            items = []
            while i < n:
                line_stripped = lines[i].strip()
                m = item_re.match(line_stripped)
                if m:
                    items.append(m.group(1))
                    i += 1
                elif (
                    line_stripped
                    and not _HEADING_RE.match(line_stripped)
                    and not _ORDERED_ITEM_RE.match(line_stripped)
                    and not _UNORDERED_ITEM_RE.match(line_stripped)
                    and not line_stripped.startswith("```")
                    and items
                ):
                    items[-1] = items[-1] + " " + line_stripped
                    i += 1
                else:
                    break
            tag = "ol" if is_ordered else "ul"
            html.append(f"<{tag}>" + "".join(f"<li>{_inline(it)}</li>" for it in items) + f"</{tag}>")
            continue

        # Blank line -> paragraph break
        if not stripped:
            flush_paragraph(para_buf)
            i += 1
            continue

        # Plain paragraph text (accumulate until blank line)
        para_buf.append(stripped)
        i += 1

    flush_paragraph(para_buf)
    return "\n".join(html)
