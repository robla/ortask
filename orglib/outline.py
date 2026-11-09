"""Read-only Org outline and local property drawers, with source locations."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .syntax import (
    ANY_HEADING_RE, BLOCK_BEGIN_RE, BLOCK_END_RE, PROPERTY_DRAWER_END_RE,
    PROPERTY_DRAWER_START_RE, PROPERTY_RE, SourceSpan,
)


@dataclass(frozen=True)
class OutlineEntry:
    """One heading; ancestor indices refer to the containing outline tuple.

    Properties are local, ordered, and may repeat. Errors describe malformed
    drawers without discarding the original document or interpreting policy;
    ``problem_line`` is the 0-based source line of the earliest one.
    """

    title: str
    level: int
    span: SourceSpan
    heading_span: SourceSpan
    ancestors: tuple[int, ...]
    properties: tuple[tuple[str, str], ...]
    drawer_span: SourceSpan | None
    errors: tuple[str, ...]
    planning_span: SourceSpan | None = None
    problem_line: int | None = None

    def property_values(self, name: str) -> tuple[str, ...]:
        return tuple(v for k, v in self.properties if k.casefold() == name.casefold())


def parse_outline(text: str) -> tuple[OutlineEntry, ...]:
    """Read all headings, as Org does.

    A column-0 heading line is a heading even between ``#+begin_`` and
    ``#+end_``; Org escapes a literal one inside a block as ``,*``. The heading
    ends the block, which matches the task parser (docs/identifiers.md).
    Drawer-like text inside a block is still ignored. Drawers may follow a
    planning line. Detached or repeated property drawers
    are errors rather than inherited metadata. Character spans retain CRLFs.
    """
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))

    def span(start: int, end: int) -> SourceSpan:
        return SourceSpan(offsets[start], offsets[end], start, end)

    headings: list[tuple[int, int, str, tuple[int, ...]]] = []
    stack: list[int] = []
    in_block = False
    visible: set[int] = set()
    for i, line in enumerate(lines):
        match = ANY_HEADING_RE.match(line.rstrip("\r\n"))
        if in_block and not match:
            in_block = not bool(BLOCK_END_RE.match(line))
            continue
        in_block = False
        if not match and BLOCK_BEGIN_RE.match(line):
            in_block = True
            continue
        visible.add(i)
        if not match:
            continue
        level = len(match.group("stars"))
        while stack and headings[stack[-1]][1] >= level:
            stack.pop()
        headings.append((i, level, match.group("title"), tuple(stack)))
        stack.append(len(headings) - 1)

    entries = []
    for index, (line, level, title, ancestors) in enumerate(headings):
        body_end = headings[index + 1][0] if index + 1 < len(headings) else len(lines)
        subtree_end = next(
            (h[0] for h in headings[index + 1:] if h[1] <= level), len(lines)
        )
        start = line + 1
        planning_span = None
        if start < body_end and re.match(
            r"^[ \t]*(?:SCHEDULED|DEADLINE|CLOSED):", lines[start]
        ):
            planning_span = span(start, start + 1)
            start += 1
        properties: list[tuple[str, str]] = []
        errors = []
        problem_lines = []
        drawer_span = None
        drawers = [i for i in range(line + 1, body_end)
                   if i in visible and PROPERTY_DRAWER_START_RE.match(lines[i])]
        if len(drawers) > 1:
            errors.append("multiple property drawers")
            problem_lines.append(drawers[1])
        if drawers and drawers[0] != start:
            errors.append("property drawer must follow heading or planning line")
            problem_lines.append(drawers[0])
        if drawers and drawers[0] == start:
            end = start + 1
            while end < body_end and not PROPERTY_DRAWER_END_RE.match(lines[end]):
                match = PROPERTY_RE.match(lines[end].rstrip("\r\n"))
                if match:
                    properties.append((match.group("name"), match.group("value")))
                else:
                    errors.append(f"malformed property at line {end + 1}")
                    problem_lines.append(end)
                end += 1
            if end == body_end:
                errors.append("unterminated property drawer")
                problem_lines.append(start)
            else:
                drawer_span = span(start, end + 1)
        entries.append(OutlineEntry(
            title, level, span(line, subtree_end), span(line, line + 1),
            ancestors, tuple(properties), drawer_span, tuple(errors),
            planning_span, min(problem_lines, default=None),
        ))
    return tuple(entries)
