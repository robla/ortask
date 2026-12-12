"""A task read top to bottom (t0066): attribution, description, comments, notes.

Shared by ``orti``'s Comments view and ``ort show``. Fixed-width ``: ``
prefixes are Org delimiters for Emacs readers and are never shown here.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
import textwrap

import orglib

from . import comments as native_comments
from . import tasks

_FIXED_RE = re.compile(r"^:(?: |$)")
_PROPERTY_RE = re.compile(r"^\s*:(?P<name>[^:\s]+):\s*(?P<value>.*?)\s*$")
_STAMP_RE = re.compile(r"\[(\d{4}-\d{2}-\d{2})(?: \w+)?(?: (\d{1,2}:\d{2}))?\]")


def unfix(lines) -> list[str]:
    """Drop fixed-width ``: `` prefixes; other lines are unchanged."""
    return [line[2:] if _FIXED_RE.match(line) else line for line in lines]


def short_time(stamp: str) -> str:
    """``[2026-11-04 Wed 10:02]`` → ``2026-11-04 10:02``."""
    match = _STAMP_RE.search(stamp or "")
    if not match:
        return stamp or ""
    return " ".join(part for part in match.groups() if part)


@dataclass(frozen=True)
class Conversation:
    ref: str
    heading: str
    attribution: str
    description: list[str]
    comments: list[native_comments.Comment]
    notes: list[str]


def task_properties(text: str, task_id: str) -> dict[str, str]:
    metadata = tasks.task_metadata(text, task_id)
    found: dict[str, str] = {}
    for line in metadata.prefix_lines:
        match = _PROPERTY_RE.match(line)
        if match and match.group("name").upper() not in {"PROPERTIES", "END"}:
            found.setdefault(match.group("name").upper(), match.group("value"))
    return found


def attribution(text: str, task_id: str) -> str:
    """``Reported by octocat · 2026-11-03 09:15 · owner/repo#12``, or empty."""
    props = task_properties(text, task_id)
    parts = []
    if props.get("REPORTER"):
        parts.append(f"Reported by {props['REPORTER']}")
    if props.get("CREATED"):
        parts.append(short_time(props["CREATED"]))
    if props.get("GH_ISSUE"):
        parts.append(props["GH_ISSUE"])
    return " · ".join(parts)


def read(text: str, task_id: str) -> Conversation:
    metadata = tasks.task_metadata(text, task_id)
    item = tasks.resolve_task(orglib.parse(text).tasks(), task_id)
    description = unfix(metadata.prose_lines)
    while description and not description[0].strip():
        description.pop(0)
    while description and not description[-1].strip():
        description.pop()
    tags = f"  :{item.tags}:" if item.tags else ""
    return Conversation(
        ref=item.ref,
        heading=f"{item.ref} {item.text}  ·  {item.state}{tags}",
        attribution=attribution(text, task_id),
        description=description,
        comments=native_comments.task_comments(text, task_id),
        notes=unfix(native_comments.local_notes(text, task_id)),
    )


def comment_header(note: native_comments.Comment) -> str:
    header = f"{note.author or '(unknown)'} · {short_time(note.created)}"
    return header if note.source_id else header + " (local, not posted)"


def folded_summary(notes: list[native_comments.Comment]) -> str:
    """``3 comments: hubot, octocat (2)``."""
    if not notes:
        return "no comments"
    counts = Counter(note.author or "(unknown)" for note in notes)
    authors = ", ".join(
        name if count == 1 else f"{name} ({count})" for name, count in counts.items()
    )
    noun = "comment" if len(notes) == 1 else "comments"
    return f"{len(notes)} {noun}: {authors}"


@dataclass(frozen=True)
class Line:
    """One display line. ``comment`` is the index of the comment it belongs to."""

    text: str
    style: str = ""
    comment: int | None = None
    header: bool = False
    local_note: bool = False


def _wrap(lines: list[str], width: int, indent: str) -> list[str]:
    out = []
    for line in lines:
        if not line.strip():
            out.append("")
            continue
        out.extend(textwrap.wrap(
            line, max(width - len(indent), 20),
            initial_indent=indent, subsequent_indent=indent,
            break_long_words=False, break_on_hyphens=False,
            drop_whitespace=True,
        ) or [indent])
    return out


def description_lines(description: list[str], width: int) -> list[Line]:
    """Wrapped draft prose and the gap before the next section."""
    lines = _wrap(description or ["(no description)"], width, "")
    return [Line(text) for text in lines] + [Line("")]


def render(conversation: Conversation, folded: set[int], width: int = 80) -> list[Line]:
    """The view as display lines; ``folded`` holds indices of folded comments."""
    lines = [Line(conversation.heading, "bold")]
    if conversation.attribution:
        lines.append(Line(conversation.attribution, "dim"))
    lines.append(Line("─" * min(width, 72), "dim"))
    lines += description_lines(conversation.description, width)
    return lines + thread(conversation, folded, width)


def thread(conversation: Conversation, folded: set[int], width: int = 80) -> list[Line]:
    """The comments and local notes alone, as in ``render``."""
    lines: list[Line] = []
    notes = conversation.comments
    if notes and len(folded) == len(notes):
        lines.append(Line(f"── {folded_summary(notes)} (+ to unfold all)", "dim"))
    for index, note in enumerate(notes):
        if lines:
            lines.append(Line("", comment=index))
        body = [line for line in unfix(note.text)]
        if index in folded:
            first = next((line.strip() for line in body if line.strip()), "")
            preview = f' · "{first[:60]}{"…" if len(first) > 60 else ""}"' if first else ""
            lines.append(Line(f"▸ {comment_header(note)}{preview}", "bold", index, True))
            continue
        lines.append(Line(f"▾ {comment_header(note)}", "bold", index, True))
        lines += [Line(text, comment=index) for text in _wrap(body, width, "  ")]
    if conversation.notes:
        lines.append(Line(""))
        heading = "── Local notes " + "─" * max(min(width, 72) - 15, 0)
        lines.append(Line(heading, "dim", local_note=True))
        lines.extend(Line(text, local_note=True) for text in _wrap(conversation.notes, width, "  "))
    return lines


def show_lines(text: str, task_id: str, width: int = 80) -> list[str]:
    """The task as ``ort show`` prints it: laid out as in ``orti``, unfolded."""
    talk = read(text, task_id)
    metadata = tasks.task_metadata(text, task_id)
    items = orglib.parse(text).tasks()
    item = tasks.resolve_task(items, task_id)
    priority = f" [#{item.priority}]" if item.priority else ""
    tags = f"  :{item.tags}:" if item.tags else ""
    lines = [Line(f"{item.ref} {item.text}  ·  {item.state}{priority}{tags}")]
    if talk.attribution:
        lines.append(Line(talk.attribution))
    if metadata.planning:
        lines.append(Line(metadata.planning.strip()))
    lines.append(Line("─" * min(width, 72)))
    lines += description_lines(talk.description, width)
    subtasks = tasks.descendant_items(items, item, text.splitlines())
    if subtasks:
        lines.append(Line("Subtasks"))
        lines += [
            Line("  " * (sub.level - item.level) + f"{sub.state:<5} {sub.ref} {sub.text}")
            for sub in subtasks
        ]
        lines.append(Line(""))
    if talk.comments:
        lines.append(Line(f"Comments ({len(talk.comments)})"))
        lines.append(Line(""))
    lines += thread(talk, set(), width)
    return [line.text for line in lines]

def body_view(prose_lines) -> tuple[str, tuple[int, int] | None]:
    """Body text for ``orti``, and the blank-line frame of a fixed-width body.

    A body that is only a fixed-width block (an imported description), apart
    from blank lines around it, is shown without its ``: `` prefixes; the frame
    lets :func:`body_prose` put them back. Any other body is shown as it is.
    """
    lines = list(prose_lines)
    leading = 0
    while leading < len(lines) and not lines[leading].strip():
        leading += 1
    trailing = 0
    while trailing < len(lines) - leading and not lines[len(lines) - 1 - trailing].strip():
        trailing += 1
    block = lines[leading:len(lines) - trailing]
    if not block or not all(_FIXED_RE.match(line) for line in block):
        return "\n".join(lines), None
    return "\n".join(unfix(block)), (leading, trailing)


def body_prose(shown: str, frame: tuple[int, int]) -> str:
    """The Org body for text edited in a fixed-width Body."""
    if not shown.strip():
        return ""
    leading, trailing = frame
    block = [f": {line}" if line else ":" for line in shown.split("\n")]
    return "\n".join([""] * leading + block + [""] * trailing)
