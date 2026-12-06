"""The ``pmgr report`` model and its layouts (t0058; see ``docs/report.md``).

A report is built in two steps: ``build_report`` reads the registry into a
``Report``, and a named layout in ``LAYOUTS`` renders it as text. A new layout
is one more renderer over the same model. The project rows and summary lines
come from ``projectview``, the same code ``pmgr -i`` draws with, so the report
reads as a static version of the navigator. Nothing here writes to disk,
parses command-line arguments, or exits.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import dependencies, manager, projectview
from .tasks import task_record

OPEN_STATE = "TODO"
#: Statuses whose tasks were read and can be listed.
_READABLE_STATUSES = ("ok", "duplicate_ids")
#: Report width: titles pad to it, and task rows align their ``:line`` to it.
WIDTH = 80


@dataclass
class ReportTask:
    """One heading in a report: its ``ort list --json`` record and context.

    ``ref`` is the heading's document-local selector (its ID, or ``lLINE``).
    ``note`` is the task list's dependency marker, if any. ``children`` holds
    only subtrees that contain open work.
    """

    record: dict
    ref: str
    note: str = ""
    children: list[ReportTask] = field(default_factory=list)

    @property
    def is_open(self) -> bool:
        return self.record["state"] == OPEN_STATE

    @property
    def priority(self) -> str | None:
        return self.record["priority"]


@dataclass
class ProjectSection:
    """One registered project: navigator inputs, status, and open-task tree."""

    project: manager.Project
    metadata: manager.ProjectMetadata
    snapshot: manager.ProjectSnapshot
    status: str
    tasks: list[ReportTask]

    @property
    def name(self) -> str:
        return self.project.name

    @property
    def priority(self) -> str | None:
        return self.metadata.priority.upper() if self.metadata.priority else None

    @property
    def readable(self) -> bool:
        return self.status in _READABLE_STATUSES

    def open_tasks(self):
        return (t for t in walk(self.tasks) if t.is_open)


@dataclass
class HighPriorityGroup:
    """One project's entry in the high-priority section.

    A prioritized project lists its tasks. An unprioritized one gets only a
    count of its open ``[#A]`` tasks, in ``summary_count``.
    """

    section: ProjectSection
    tasks: list[ReportTask]
    summary_count: int = 0


def high_priority_levels(project_priority: str | None) -> tuple[str, ...]:
    """Task priorities that count as high priority in a project.

    A task's importance depends on its project's: a ``[#B]`` task in an
    ``[A]`` project outranks an ``[#A]`` task in a ``[C]`` one. So an ``[A]``
    project contributes ``[#A]`` and ``[#B]`` tasks, any other prioritized
    project its ``[#A]`` tasks. Unprioritized projects are summarized instead
    (see ``Report.high_priority``). Only explicit cookies count: Org reads an
    unmarked heading as ``B``, which would list every task.
    """
    return ("A", "B") if project_priority == "A" else ("A",)


@dataclass
class Report:
    registry: str
    generated: datetime
    projects: list[ProjectSection]

    def high_priority(self) -> list[HighPriorityGroup]:
        """High-priority work grouped by project, in registry order."""
        groups = []
        for section in self.projects:
            if section.priority is None:
                count = sum(1 for t in section.open_tasks() if t.priority == "A")
                if count:
                    groups.append(HighPriorityGroup(section, [], count))
                continue
            levels = high_priority_levels(section.priority)
            found = [t for t in section.open_tasks() if t.priority in levels]
            if found:
                groups.append(HighPriorityGroup(section, found))
        return groups


def walk(tasks: list[ReportTask]):
    for task in tasks:
        yield task
        yield from walk(task.children)


def _open_tree(items: list, notes: dict[int, str]) -> list[ReportTask]:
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
            note=notes.get(item.line_num, "") if item.state == OPEN_STATE else "",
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


def _dependency_notes(text: str) -> dict[int, str]:
    if not text:
        return {}
    try:
        by_line = dependencies.dependencies_by_line(text)
    except ValueError:
        return {}
    return {
        line: dependencies.DEPENDENCY_NOTES[info.status]
        for line, info in by_line.items()
        if info.status in dependencies.DEPENDENCY_NOTES
    }


def build_report(
    workspace: Path, registry_display: str, now: datetime | None = None
) -> Report:
    """Read every registered project into a report, in registry order."""
    sources = sorted(
        manager.read_project_sources(workspace),
        key=lambda s: manager.project_priority_sort_key(s.project, s.metadata),
    )
    sections = [
        ProjectSection(
            project=source.project,
            metadata=source.metadata,
            snapshot=manager.read_project_snapshot(source.project),
            status=source.record["status"],
            tasks=_open_tree(source.tasks, _dependency_notes(source.text)),
        )
        for source in sources
    ]
    return Report(
        registry=registry_display,
        generated=now or datetime.now().astimezone(),
        projects=sections,
    )


# ---------------------------------------------------------------------------
# Layouts


def _title(left: str, right: str) -> str:
    gap = WIDTH - len(left) - len(right)
    return f"{left}{' ' * max(gap, 2)}{right}"


def _task_row(task: ReportTask, depth: int) -> str:
    """The task list's row, without its number, cursor, or disclosure mark."""
    record = task.record
    left = f"  {record['state']:<6}  {'  ' * depth}{_task_label(task)}"
    location = f":{record['line']}"
    return f"{left:<{WIDTH - len(location) - 2}}  {location}"


def _task_label(task: ReportTask) -> str:
    record = task.record
    parts = [task.ref]
    if task.priority:
        parts.append(f"[#{task.priority}]")
    parts.append(record["title"])
    if record["tags"]:
        parts.append(":" + ":".join(record["tags"]) + ":")
    if task.note:
        parts.append(task.note)
    return " ".join(parts)


def _tree_rows(tasks: list[ReportTask], depth: int = 0) -> list[str]:
    rows = []
    for task in tasks:
        rows.append(_task_row(task, depth))
        rows.extend(_tree_rows(task.children, depth + 1))
    return rows


def _project_label(section: ProjectSection) -> str:
    return f"[{projectview.project_priority(section.metadata)}] {section.name}"


def _section_heading(section: ProjectSection, now_ns: int) -> str:
    """The navigator's summary line for this project, plus workload and age."""
    parts = [
        _project_label(section),
        projectview.project_summary(section.project, section.metadata),
        projectview.project_tasks(section.project, section.snapshot),
    ]
    age = projectview.project_modified(section.snapshot, now_ns=now_ns)
    if age != projectview.UNKNOWN_AGE:
        parts.append(age)
    return "  ·  ".join(parts)


def render_standard(report: Report) -> str:
    """Projects at a glance, high-priority work, then each project's tasks."""
    now_ns = int(report.generated.timestamp() * 1_000_000_000)
    lines = [
        _title("Project report", f"Registry: {report.registry}"),
        f"{report.generated:%Y-%m-%d %H:%M %Z}".rstrip()
        + " · open only · priority order",
        "",
        "Projects",
    ]
    if not report.projects:
        lines.append("  (no registered projects)")
    lines.extend(
        "  " + projectview.navigator_row(
            s.project, s.metadata, s.snapshot, now_ns=now_ns
        )
        for s in report.projects
    )

    lines += ["", "High priority"]
    groups = report.high_priority()
    if not groups:
        lines.append("  (none)")
    for group in groups:
        label = _project_label(group.section)
        if group.summary_count:
            noun = "task" if group.summary_count == 1 else "tasks"
            lines.append(f"{label}  ·  {group.summary_count} [#A] {noun}, listed below")
            continue
        lines.append(label)
        lines.extend(_task_row(task, 0) for task in group.tasks)

    for section in report.projects:
        if not (section.readable and section.tasks):
            continue
        lines += ["", _section_heading(section, now_ns)]
        if section.metadata.description:
            lines.append(f"  {section.metadata.description}")
        lines.extend(_tree_rows(section.tasks))
    return "\n".join(lines) + "\n"


def render_brief(report: Report) -> str:
    """Show the open workload, a limited priority list, and project issues."""
    open_count = sum(1 for section in report.projects for _ in section.open_tasks())
    lines = [
        f"Project report · {len(report.projects)} registered · {open_count} open tasks",
        "",
        "High priority",
    ]
    groups = report.high_priority()
    rows = [
        f"  {_project_label(group.section)}  {_task_label(task)}"
        for group in groups
        for task in group.tasks
    ]
    limit = 5
    lines.extend(rows[:limit])
    if len(rows) > limit:
        lines.append(f"  … {len(rows) - limit} more high-priority tasks")
    summary = sum(group.summary_count for group in groups)
    if summary:
        noun = "task" if summary == 1 else "tasks"
        lines.append(f"  {summary} [#A] {noun} in unprioritized projects")
    if not groups:
        lines.append("  (none)")

    issue_labels = {
        "broken": "Broken project or task-file link",
        "duplicate_ids": "Duplicate task IDs",
        "no_task_file": "Missing task file",
        "unreadable": "Unreadable task file",
    }
    issues = [
        f"  {section.name}  {section.project.warning or issue_labels[section.status]}"
        for section in report.projects
        if section.status in issue_labels
    ]
    if issues:
        lines.extend(["", "Project issues", *issues])
    return "\n".join(lines) + "\n"


LAYOUTS: dict[str, Callable[[Report], str]] = {
    "brief": render_brief,
    "standard": render_standard,
}
DEFAULT_LAYOUT = "standard"
