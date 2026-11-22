"""The ``pmgr report`` model and its layouts (t0058; see ``docs/report.md``).

A report is built in two steps: ``build_report`` reads the registry into a
``Report``, and a named layout in ``LAYOUTS`` renders it as text. A new layout
is one more renderer over the same model. Nothing here writes to disk, parses
command-line arguments, or exits.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import manager
from .tasks import task_record

OPEN_STATE = "TODO"
HIGH_PRIORITY = "A"
# Statuses whose tasks were read and can be listed.
_READABLE_STATUSES = ("ok", "duplicate_ids")


@dataclass
class ReportTask:
    """One heading in a report: its ``ort list --json`` record and location.

    ``ref`` is the heading's document-local selector (its ID, or ``lLINE``).
    ``children`` holds only subtrees that contain open work.
    """

    record: dict
    ref: str
    location: str
    children: list[ReportTask] = field(default_factory=list)

    @property
    def is_open(self) -> bool:
        return self.record["state"] == OPEN_STATE


@dataclass
class ProjectSection:
    """One registered project: its metadata, status, and open-task tree."""

    name: str
    priority: str | None
    description: str | None
    status: str
    warning: str | None
    file: str | None
    tasks: list[ReportTask]

    @property
    def readable(self) -> bool:
        return self.status in _READABLE_STATUSES


@dataclass
class Report:
    registry: str
    generated: datetime
    projects: list[ProjectSection]

    def high_priority(self) -> list[tuple[ProjectSection, list[ReportTask]]]:
        """Open ``[#A]`` tasks at any depth, grouped by project in order."""
        groups = []
        for section in self.projects:
            found = [t for t in _walk(section.tasks)
                     if t.is_open and t.record["priority"] == HIGH_PRIORITY]
            if found:
                groups.append((section, found))
        return groups


def _walk(tasks: list[ReportTask]):
    for task in tasks:
        yield task
        yield from _walk(task.children)


def _open_tree(items: list, file_display: str) -> list[ReportTask]:
    """Nest headings by level, keeping only subtrees with open tasks.

    A closed heading stays when it has open descendants, so they remain
    attached to their parent.
    """
    roots: list[ReportTask] = []
    stack: list[tuple[int, ReportTask]] = []
    for item in items:
        node = ReportTask(
            record=task_record(item),
            ref=item.ref or (item.id or f"l{item.line_num + 1}"),
            location=f"{file_display}:{item.line_num + 1}",
        )
        while stack and stack[-1][0] >= item.level:
            stack.pop()
        (stack[-1][1].children if stack else roots).append(node)
        stack.append((item.level, node))
    return _prune(roots)


def _prune(tasks: list[ReportTask]) -> list[ReportTask]:
    kept = []
    for task in tasks:
        task.children = _prune(task.children)
        if task.is_open or task.children:
            kept.append(task)
    return kept


def build_report(
    workspace: Path, registry_display: str, now: datetime | None = None
) -> Report:
    """Read every registered project into a report, in registry order."""
    sources = sorted(
        manager.read_project_sources(workspace),
        key=lambda s: manager.project_priority_sort_key(s.project, s.metadata),
    )
    sections = []
    for source in sources:
        record = source.record
        file_display = (
            manager.friendly_path(Path(record["file"])) if record["file"] else ""
        )
        sections.append(ProjectSection(
            name=record["project"],
            priority=record["priority"],
            description=record["description"],
            status=record["status"],
            warning=record.get("warning") or (
                "clashing IDs: " + ", ".join(record["clashing_ids"])
                if record.get("clashing_ids") else None
            ),
            file=record["file"],
            tasks=_open_tree(source.tasks, file_display),
        ))
    return Report(
        registry=registry_display,
        generated=now or datetime.now().astimezone(),
        projects=sections,
    )


# ---------------------------------------------------------------------------
# Layouts


def _task_line(task: ReportTask, indent: int) -> str:
    record = task.record
    parts = []
    if not task.is_open:
        parts.append(record["state"])
    parts.append(task.ref)
    if record["priority"]:
        parts.append(f"[#{record['priority']}]")
    parts.append(record["title"])
    if record["tags"]:
        parts.append(":" + ":".join(record["tags"]) + ":")
    return "  " * indent + " ".join(parts) + "  " + task.location


def _tree_lines(tasks: list[ReportTask], indent: int) -> list[str]:
    lines = []
    for task in tasks:
        lines.append(_task_line(task, indent))
        lines.extend(_tree_lines(task.children, indent + 1))
    return lines


def _project_heading(section: ProjectSection) -> str:
    heading = section.name
    if section.priority:
        heading += f" [#{section.priority}]"
    if section.description:
        heading += f" — {section.description}"
    return heading


def _project_problem(section: ProjectSection) -> str | None:
    """One line for a source that could not be listed (or, for clashing IDs,
    a note above the tasks that still are)."""
    if section.status == "no_task_file":
        return "(no task file)"
    if section.status == "ok":
        return None
    note = f"({section.status}"
    if section.warning:
        note += f": {section.warning}"
    return note + ")"


def render_standard(report: Report) -> str:
    """High-priority tasks by project, then each project's open tasks."""
    lines = [
        "TODO report",
        f"Registry: {report.registry}",
        f"Generated: {report.generated:%Y-%m-%d %H:%M %Z}".rstrip(),
        "",
        "== High priority ==",
    ]
    groups = report.high_priority()
    if not groups:
        lines.append("(none)")
    for section, tasks in groups:
        lines.append(section.name)
        lines.extend(_task_line(task, 1) for task in tasks)

    if not report.projects:
        lines += ["", "(no registered projects)"]
    for section in report.projects:
        lines += ["", f"== {_project_heading(section)} =="]
        problem = _project_problem(section)
        if problem:
            lines.append(problem)
        if section.readable:
            if section.tasks:
                lines.extend(_tree_lines(section.tasks, 0))
            else:
                lines.append("(no open tasks)")
    return "\n".join(lines) + "\n"


LAYOUTS: dict[str, Callable[[Report], str]] = {
    "standard": render_standard,
}
DEFAULT_LAYOUT = "standard"
