"""Single-issue GitHub sync (t0060.3): fields, merge bases, plans, Org edits.

A linked task names its issue in ``GH_ISSUE``. Four fields sync both ways:
title, state, description (the task's leading fixed-width block), and labels
(the heading's tags, for labels that are valid Org tags). Comments are
pull-only. Each issue's merge base is a small JSON file in the state directory.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re

from . import comments as native_comments
import orglib

from . import core, tasks, upstream_github

FIELDS = ("title", "state", "description", "labels")
_TAG_RE = re.compile(r"^\w+$")
_FIXED_RE = re.compile(r"^:(?: |$)")
_ISSUE_RE = re.compile(r"^(?P<repo>[A-Za-z0-9-]+/[A-Za-z0-9_.-]+)#(?P<number>\d+)$")
_TAG_PROTECTION = "​"


class SyncError(ValueError):
    """A task that cannot be synced, or a refused sync."""


# ---------------------------------------------------------------------------
# Shared with import: how GitHub values are written into Org
# ---------------------------------------------------------------------------

def task_title(title: str) -> str:
    """One heading-safe line; a tag-like ending gets an invisible guard."""
    title = " ".join(title.split())
    title = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", title)
    if re.search(r"(?:^|\s):[\w:]+:$", title):
        title += _TAG_PROTECTION
    return title


def task_state(state: str, state_reason: str | None) -> str:
    if state == "open":
        return "TODO"
    if state_reason in {"not_planned", "duplicate"}:
        return "MOOT"
    return "DONE"


def literal(text: str) -> list[str]:
    """Fixed-width lines keep Markdown headings and drawers literal in Org."""
    return [f": {line}" if line else ":" for line in _body_lines(text)]


def when(stamp: str) -> datetime:
    """GitHub's UTC time, as the local time ``CREATED`` records."""
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def org_tags(labels: tuple[str, ...]) -> list[str]:
    """The labels that can be Org tags, in GitHub's order."""
    return [label for label in labels if _TAG_RE.match(label)]


def _body_lines(text: str) -> list[str]:
    text = normalize_body(text)
    return text.split("\n") if text else []


def normalize_body(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


# ---------------------------------------------------------------------------
# Field values
# ---------------------------------------------------------------------------

def _state_value(keyword: str) -> str:
    if keyword == "TODO":
        return "open"
    if keyword == "DONE":
        return "completed"
    return "not_planned"


def remote_fields(issue: upstream_github.Issue) -> dict:
    return {
        "title": task_title(issue.title).rstrip(_TAG_PROTECTION),
        "state": _state_value(task_state(issue.state, issue.state_reason)),
        "description": normalize_body(issue.body),
        "labels": sorted(org_tags(issue.labels)),
    }


@dataclass(frozen=True)
class LinkedTask:
    item: core.TodoItem
    repository: str
    number: int
    description_span: tuple[int, int] | None  # source lines of the block
    fields: dict
    comment_ids: frozenset[str] = field(default_factory=frozenset)


def linked_task(text: str, task_id: str) -> LinkedTask:
    """Read a task's link and its four synced fields from Org text."""
    item = tasks.resolve_task(orglib.parse(text).tasks(), task_id)
    metadata = tasks.task_metadata(text, item.ref)
    lines = text.splitlines()
    link = None
    for line in metadata.prefix_lines:
        match = re.match(r"^\s*:GH_ISSUE:\s*(\S+)\s*$", line, re.IGNORECASE)
        if match:
            link = _ISSUE_RE.match(match.group(1))
            if link is None:
                raise SyncError(f"{item.ref}: unreadable GH_ISSUE {match.group(1)!r}")
    if link is None:
        raise SyncError(f"{item.ref} is not linked to a GitHub issue (no GH_ISSUE)")

    span = None
    start = metadata.prose_start
    while start < metadata.prose_end and not lines[start].strip():
        start += 1
    if start < metadata.prose_end and _FIXED_RE.match(lines[start]):
        end = start
        while end < metadata.prose_end and _FIXED_RE.match(lines[end]):
            end += 1
        span = (start, end)
    description = (
        "\n".join(line[2:] for line in lines[span[0]:span[1]]) if span else ""
    )
    ids = frozenset(
        note.source_id
        for note in native_comments.task_comments(text, item.ref)
        if note.source_id
    )
    return LinkedTask(
        item=item,
        repository=link.group("repo").lower(),
        number=int(link.group("number")),
        description_span=span,
        fields={
            "title": item.text.rstrip(_TAG_PROTECTION),
            "state": _state_value(item.state),
            "description": normalize_body(description),
            "labels": sorted(tag for tag in (item.tags or "").split(":") if tag),
        },
        comment_ids=ids,
    )


# ---------------------------------------------------------------------------
# Merge bases
# ---------------------------------------------------------------------------

def _state_home() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")


def base_path(repository: str, number: int) -> Path:
    owner, repo = repository.split("/", 1)
    return _state_home() / "ortask" / "ext" / "gh" / owner / repo / "issues" / f"{number}.json"


def read_base(text: str, repository: str, number: int) -> dict | None:
    """This issue's base fields, seeded from the file's import snapshot."""
    path = base_path(repository, number)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["fields"]
    match = re.search(r"^#\+ORTASK_IMPORT_BASE:\s*([0-9a-f]{64})\s*$", text, re.MULTILINE)
    if not match:
        return None
    snapshot = _state_home() / "ortask" / "imports" / f"{match.group(1)}.json"
    if not snapshot.exists():
        return None
    data = json.loads(snapshot.read_text(encoding="utf-8"))
    if data.get("repository") != repository:
        return None
    for row in data.get("issues", []):
        if row.get("number") == number:
            known = {name: row[name] for name in upstream_github.Issue.__dataclass_fields__ if name in row}
            known["labels"] = tuple(known.get("labels", ()))
            return remote_fields(upstream_github.Issue(**known))
    return None


def write_base(repository: str, number: int, fields: dict) -> None:
    path = base_path(repository, number)
    path.parent.mkdir(parents=True, exist_ok=True)
    core.atomic_write(path, json.dumps({"fields": fields}, indent=2, sort_keys=True) + "\n")


# ---------------------------------------------------------------------------
# Plans
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FieldChange:
    name: str
    base: object
    local: object
    remote: object


@dataclass
class PullPlan:
    task: LinkedTask
    remote: dict
    apply: list[FieldChange]        # remote values to write locally
    pending: list[FieldChange]      # local changes left for push
    conflicts: list[FieldChange]
    new_comments: list[upstream_github.Comment]
    new_base: dict


def plan_pull(
    task: LinkedTask,
    base: dict | None,
    issue: upstream_github.Issue,
    issue_comments: list[upstream_github.Comment],
    resolve: str | None = None,
) -> PullPlan:
    """Field-level three-way merge. ``resolve`` is ``ours``, ``theirs``, or None."""
    remote = remote_fields(issue)
    apply, pending, conflicts = [], [], []
    new_base = dict(remote)
    for name in FIELDS:
        b = base.get(name) if base is not None else None
        local, theirs = task.fields[name], remote[name]
        change = FieldChange(name, b, local, theirs)
        if local == theirs:
            continue
        if base is not None and local == b:
            apply.append(change)
        elif base is not None and theirs == b:
            pending.append(change)
        elif resolve == "theirs":
            apply.append(change)
        elif resolve == "ours":
            pending.append(change)  # base takes the remote value, so push may send it
        else:
            conflicts.append(change)
    new_comments = [
        note for note in issue_comments if str(note.id) not in task.comment_ids
    ]
    return PullPlan(task, remote, apply, pending, conflicts, new_comments, new_base)


def apply_pull(text: str, plan: PullPlan) -> str:
    """Write a conflict-free plan's remote values and new comments into ``text``."""
    if plan.conflicts:
        raise SyncError("a plan with conflicts cannot be applied")
    ref = plan.task.item.ref
    for change in plan.apply:
        lines = None
        if change.name == "title":
            lines = tasks.change_text(text, ref, task_title(change.remote) or "(untitled)")
        elif change.name == "state":
            keyword = {"open": "TODO", "completed": "DONE"}.get(change.remote, "MOOT")
            lines = tasks.change_state(text, ref, keyword)
        elif change.name == "labels":
            lines = set_tags(text, ref, change.remote)
        elif change.name == "description":
            lines = set_description(text, ref, change.remote)
        if lines is not None:
            text = core.lines_to_text(lines)
    for note in plan.new_comments:
        body = literal(note.body) or [":"]
        lines = native_comments.add_comment(
            text, ref, "\n".join(body), note.author, when(note.created_at),
            extra=(("SOURCE_ID", str(note.id)), ("GH_URL", note.url)),
        )
        text = core.lines_to_text(lines)
    return text


def set_tags(text: str, task_id: str, tags: list[str]) -> list[str] | None:
    """Replace one heading's own tags, leaving the rest of the line alone."""
    item = tasks.resolve_task(orglib.parse(text).tasks(), task_id)
    if sorted(tag for tag in (item.tags or "").split(":") if tag) == sorted(tags):
        return None
    lines = text.splitlines()
    line = lines[item.line_num]
    match = core.HEADING_RE.fullmatch(line)
    if match is None:
        raise SyncError("task heading cannot be rewritten safely")
    if match.group("tags") is not None:
        head = line[:match.start("tags") - 1].rstrip()
    else:
        head = line.rstrip()
    lines[item.line_num] = f"{head}  :{':'.join(tags)}:" if tags else head
    return lines


def set_description(text: str, task_id: str, description: str) -> list[str]:
    """Replace the task's leading fixed-width block with ``description``."""
    task = linked_task(text, task_id)
    lines = text.splitlines()
    block = literal(description)
    if task.description_span is not None:
        start, end = task.description_span
        lines[start:end] = block
    elif block:
        at = tasks.task_metadata(text, task.item.ref).prose_start
        lines[at:at] = ["", *block]
    return lines


def push_payload(
    task: LinkedTask, base: dict, issue: upstream_github.Issue,
) -> dict:
    """The GitHub fields to change: those whose local value left the base."""
    payload: dict = {}
    for name in FIELDS:
        if task.fields[name] == base.get(name):
            continue
        value = task.fields[name]
        if name == "title":
            payload["title"] = value
        elif name == "description":
            payload["body"] = value
        elif name == "labels":
            # Labels that cannot be Org tags are kept as they are on GitHub.
            kept = [label for label in issue.labels if not _TAG_RE.match(label)]
            payload["labels"] = [*value, *kept]
        elif name == "state":
            payload["state"] = "open" if value == "open" else "closed"
            if value != "open":
                payload["state_reason"] = value
    return payload
