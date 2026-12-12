"""Task comments (t0063): child headings under a task's ``Comments`` heading.

A comment is a heading one level below ``Comments``; its drawer holds
``AUTHOR``, ``CREATED``, and ``CREATED_TZ`` (plus ``SOURCE_ID`` and ``GH_URL``
when imported), and its text is the heading's body.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

import orglib

from .core import ORG_HEADING_RE, subtree_end
from .tasks import created_properties, ensure_task_id, resolve_task

COMMENTS_TITLE = "Comments"
#: A task's Org-only notes: never imported, and never eligible to publish.
LOCAL_NOTES_TITLE = "Local notes"
_PROPERTY_RE = re.compile(r"^\s*:(?P<name>[^:\s]+):\s*(?P<value>.*?)\s*$")


@dataclass(frozen=True)
class Comment:
    author: str
    created: str
    text: tuple[str, ...]
    line_num: int
    source_id: str = ""


def _level(line: str) -> int:
    return len(line) - len(line.lstrip("*"))


def _comments_heading(
    lines: list[str], line_num: int, level: int, title: str = COMMENTS_TITLE,
) -> int | None:
    """Index of the task's own child heading named ``title``, if any."""
    end = subtree_end(lines, line_num, level)
    for index in range(line_num + 1, end):
        line = lines[index]
        if (
            ORG_HEADING_RE.match(line)
            and _level(line) == level + 1
            and line[level + 1:].strip() == title
        ):
            return index
    return None


def local_notes(text: str, task_id: str) -> list[str]:
    """The lines under a task's own ``Local notes`` heading, subheadings included."""
    item = resolve_task(orglib.parse(text).tasks(), task_id)
    lines = text.splitlines()
    section = _comments_heading(lines, item.line_num, item.level, LOCAL_NOTES_TITLE)
    if section is None:
        return []
    return lines[section + 1:subtree_end(lines, section, item.level + 1)]


def comment_block(
    level: int,
    author: str,
    created: datetime | None,
    body_lines: list[str],
    extra: tuple[tuple[str, str], ...] = (),
) -> list[str]:
    """One comment heading at ``level`` with its drawer and text."""
    properties = [("AUTHOR", author), *created_properties(created), *extra]
    stamp = properties[1][1]
    return [
        "*" * level + f" {author} {stamp}",
        ":PROPERTIES:",
        *(f":{name}: {value}" for name, value in properties),
        ":END:",
        *body_lines,
    ]


def task_comments(text: str, task_id: str) -> list[Comment]:
    """The comments on one task, in file order. Raises ``TaskNotFound``."""
    item = resolve_task(orglib.parse(text).tasks(), task_id)
    lines = text.splitlines()
    section = _comments_heading(lines, item.line_num, item.level)
    if section is None:
        return []
    end = subtree_end(lines, section, item.level + 1)
    starts = [
        index for index in range(section + 1, end)
        if ORG_HEADING_RE.match(lines[index]) and _level(lines[index]) == item.level + 2
    ]
    comments = []
    for start, stop in zip(starts, [*starts[1:], end]):
        body = lines[start + 1:stop]
        props: dict[str, str] = {}
        if body and body[0].strip().upper() == ":PROPERTIES:":
            close = next(
                (i for i, line in enumerate(body) if line.strip().upper() == ":END:"),
                None,
            )
            if close is not None:
                for line in body[1:close]:
                    match = _PROPERTY_RE.match(line)
                    if match:
                        props[match.group("name").upper()] = match.group("value")
                body = body[close + 1:]
        comments.append(Comment(
            author=props.get("AUTHOR", ""),
            created=props.get("CREATED", ""),
            text=tuple(body),
            line_num=start,
            source_id=props.get("SOURCE_ID", ""),
        ))
    return comments


def add_comment(
    text: str,
    task_id: str,
    body: str,
    author: str,
    created: datetime | None = None,
    extra: tuple[tuple[str, str], ...] = (),
) -> list[str]:
    """Append an attributed comment to a task and return the new lines.

    Creates the task's ``Comments`` heading when it has none. Raises
    ``TaskNotFound``, or ``ValueError`` for empty text or text with a heading.
    """
    body_lines = body.strip("\n").split("\n")
    if not body.strip():
        raise ValueError("comment text must not be empty")
    if "\r" in body or any(ORG_HEADING_RE.match(line) for line in body_lines):
        raise ValueError("comment text cannot contain Org headings")
    items = orglib.parse(text).tasks()
    item = resolve_task(items, task_id)
    lines = text.splitlines()
    ensure_task_id(lines, items, item)
    level = item.level
    block = comment_block(level + 2, author, created, body_lines, extra)
    section = _comments_heading(lines, item.line_num, level)
    if section is None:
        # Before the task's first child heading, so subtasks keep their place.
        insert_at = next(
            (
                index
                for index in range(item.line_num + 1, len(lines))
                if ORG_HEADING_RE.match(lines[index])
            ),
            len(lines),
        )
        block.insert(0, "*" * (level + 1) + f" {COMMENTS_TITLE}")
    else:
        insert_at = subtree_end(lines, section, level + 1)
    lines[insert_at:insert_at] = block
    return lines
