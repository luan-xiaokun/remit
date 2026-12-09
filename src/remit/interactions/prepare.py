"""Inert, byte-faithful code views of Markdown fences and source files."""

from __future__ import annotations

import re
from pathlib import Path

from markdown_it import MarkdownIt

SUFFIXES = {
    "python": ".py",
    "py": ".py",
    "python3": ".py",
    "bash": ".sh",
    "sh": ".sh",
    "shell": ".sh",
    "javascript": ".js",
    "js": ".js",
    "typescript": ".ts",
    "ts": ".ts",
    "csharp": ".cs",
    "go": ".go",
}


def views_for(source, data):
    if Path(source).suffix.lower() != ".md":
        yield {
            "source": source,
            "start_line": 1,
            "start_byte": 0,
            "data": data,
            "suffix": Path(source).suffix,
            "kind": "physical",
            "skip_reason": None,
        }
        return
    lines = data.splitlines(keepends=True)
    for token in MarkdownIt("commonmark").parse(data.decode("utf-8")):
        if token.type != "fence":
            continue
        start, end = token.map
        language = (
            token.info.strip().split()[0].lower()
            if token.info.strip()
            else "unlabelled"
        )
        # Accept only exact untransformed bodies; nested/list-indented forms stay gaps.
        closed = (
            end > start + 1
            and re.fullmatch(rb" {0,3}(?:`{3,}|~{3,})[ \t]*(?:\r?\n)?", lines[end - 1])
            is not None
        )
        body = b"".join(lines[start + 1 : end - 1]) if closed else b""
        reason = (
            None
            if closed and body == token.content.encode() and language in SUFFIXES
            else "non-verbatim-or-unclosed-or-unsupported-fence"
        )
        yield {
            "source": source,
            "start_line": start + 2,
            "start_byte": sum(map(len, lines[: start + 1])),
            "data": body,
            "suffix": SUFFIXES.get(language),
            "kind": "fence",
            "skip_reason": reason,
        }
