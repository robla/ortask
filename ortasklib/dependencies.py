"""Pure, within-file dependency inspection; no writes or completion policy."""

from __future__ import annotations

import re
from dataclasses import dataclass

import orglib
from orglib.syntax import HEADING_RE, TASK_STATES

from .core import AmbiguousTask, display_id, find_by_id

#: The task-list marker for an open task that is not ready, shared by
#: ``orti``/``ptui`` and ``pmgr report``.
DEPENDENCY_NOTES = {"blocked": "[blocked]", "unevaluated": "[?]"}


@dataclass(frozen=True)
class DependencyStatus:
    """A source-backed result for one outline entry, addressed by its index."""

    entry: int
    status: str
    reasons: tuple[str, ...]
    prerequisites: tuple[int, ...]
    dependents: tuple[int, ...]
    open_subtasks: tuple[int, ...]
    ordered_predecessors: tuple[int, ...]
    problems: tuple[str, ...]


@dataclass(frozen=True)
class DependencyReport:
    entries: tuple[orglib.OutlineEntry, ...]
    states: tuple[str | None, ...]
    results: tuple[DependencyStatus, ...]
    completion: tuple[bool | None, ...]


# The one supported Org Edna form: ids(...) with an optional !done? condition.
_IDS = re.compile(r"ids\(([^()]*)\)(?:\s+!done\?)?")
_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


def _blockers(value: str) -> tuple[list[str], str | None]:
    match = _IDS.fullmatch(value.strip())
    words = match.group(1).split() if match else []
    if not words or any(not _ID.fullmatch(word) for word in words):
        return [], f"unsupported BLOCKER expression: {value}"
    return words, None


def inspect_dependencies(text: str, *, structural: bool = False) -> DependencyReport:
    """Resolve Edna ``ids(...)`` blockers against local Org IDs, without Lisp.

    Keyword declarations determine completion; without one only DONE is done.
    Structural rules are informational unless explicitly enabled by the caller.
    Unknown metadata or a reachable cycle takes precedence over blocked status.
    """
    doc = orglib.parse(text)
    entries = doc.outline()
    settings = doc.keyword_settings()
    active: set[str] = set()
    terminal: set[str] = set()
    workflow_errors = []
    for declaration in settings.declarations:
        active.update(declaration.active)
        terminal.update(declaration.terminal)
        if declaration.separators > 1 or not declaration.terminal:
            workflow_errors.append("malformed TODO declaration")
    if active & terminal:
        workflow_errors.append("TODO keyword declared both active and terminal")
    if settings.setupfile_line is not None:
        workflow_errors.append("external SETUPFILE keywords are not evaluated")
    if not settings.declarations:
        active, terminal = {"TODO"}, {"DONE"}
    known = active | terminal | set(TASK_STATES)
    states = tuple(
        entry.title.split()[0] if entry.title.split() and entry.title.split()[0] in known
        else None for entry in entries
    )
    errors = [list(entry.errors) for entry in entries]
    ids: dict[str, list[int]] = {}
    for i, entry in enumerate(entries):
        for key in ("ID", "BLOCKER", "ORDERED", "NOBLOCKING"):
            if len(entry.property_values(key)) > 1:
                errors[i].append(f"duplicate {key} property")
        for value in entry.property_values("ID"):
            if not value.strip():
                errors[i].append("empty Org ID")
            else:
                ids.setdefault(value, []).append(i)
    for value, indices in ids.items():
        if len(indices) > 1:
            for i in indices:
                errors[i].append(f"duplicate Org ID: {value}")

    def enabled(index: int, key: str) -> bool:
        values = entries[index].property_values(key)
        return bool(values and values[0].lower() not in {"", "nil", "no", "false"})

    def done(index: int) -> bool:
        return states[index] in terminal and not workflow_errors

    edges: list[list[int]] = [[] for _ in entries]
    open_subtasks: list[list[int]] = [[] for _ in entries]
    predecessors: list[list[int]] = [[] for _ in entries]
    for i, entry in enumerate(entries):
        open_subtasks[i] = [
            j for j in range(i + 1, len(entries))
            if i in entries[j].ancestors and states[j] is not None and not done(j)
        ]
        if entry.ancestors and enabled(entry.ancestors[-1], "ORDERED"):
            predecessors[i] = [
                j for j in range(i)
                if entries[j].ancestors == entry.ancestors
                and states[j] is not None and not done(j)
            ]
            if entries[entry.ancestors[-1]].errors:
                errors[i].append("malformed parent ORDERED metadata")
        for value in entry.property_values("BLOCKER"):
            words, error = _blockers(value)
            if error:
                errors[i].append(error)
            for word in words:
                targets = ids.get(word, [])
                if len(targets) != 1:
                    errors[i].append(
                        f"{'missing or outside this file' if not targets else 'duplicate'} Org ID: {word}"
                    )
                else:
                    edges[i].append(targets[0])
        if structural and not enabled(i, "NOBLOCKING"):
            edges[i].extend(open_subtasks[i])
            edges[i].extend(predecessors[i])
        edges[i] = list(dict.fromkeys(edges[i]))

    def label(i: int) -> str:
        return f"{entries[i].title} (line {entries[i].heading_span.start_line + 1})"

    def cycle_from(start: int) -> bool:
        # Iterative DFS also handles long prerequisite chains without recursion.
        visited: set[int] = set()
        visiting: set[int] = set()
        stack = [(start, False)]
        while stack:
            node, leaving = stack.pop()
            if leaving:
                visiting.discard(node)
                visited.add(node)
                continue
            if node in visiting:
                return True
            if node in visited:
                continue
            visiting.add(node)
            stack.append((node, True))
            stack.extend((target, False) for target in edges[node])
        return False

    completion = tuple(
        done(i) if not workflow_errors and state in active | terminal else None
        for i, state in enumerate(states)
    )
    results = []
    for i, entry in enumerate(entries):
        unknown = list(errors[i])
        blocked = []
        if cycle_from(i):
            unknown.append("dependency cycle reachable from this task")
        for target in edges[i]:
            unknown.extend(f"{label(target)}: {error}" for error in errors[target])
            if workflow_errors:
                unknown.extend(workflow_errors)
            elif states[target] is None or states[target] not in active | terminal:
                unknown.append(f"prerequisite has no declared TODO state: {label(target)}")
            elif not done(target):
                blocked.append(f"unfinished prerequisite: {label(target)}")
        reasons = tuple(dict.fromkeys(unknown + blocked))
        results.append(DependencyStatus(
            i, "unevaluated" if unknown else "blocked" if blocked else "ready",
            reasons, tuple(edges[i]),
            tuple(j for j, targets in enumerate(edges) if i in targets),
            tuple(open_subtasks[i]), tuple(predecessors[i]), tuple(dict.fromkeys(unknown)),
        ))
    return DependencyReport(entries, states, tuple(results), completion)


def show_dependency_lines(text: str, task_id: str) -> list[str]:
    """Render a Dependencies section for an ortask heading, without editing it."""
    report = inspect_dependencies(text)
    matches = []
    # Match the same task scope as the existing show command.
    try:
        found = find_by_id(orglib.parse(text).tasks(), task_id)
    except AmbiguousTask:
        return ["", "Dependencies: unevaluated", "  duplicate task ID"]
    task_lines = {found.line_num} if found is not None else set()
    for i, entry in enumerate(report.entries):
        if entry.heading_span.start_line in task_lines and HEADING_RE.match(
            text[entry.heading_span.start:entry.heading_span.end].rstrip("\r\n")
        ):
            matches.append(i)
    if not matches:
        return ["", "Dependencies: unevaluated", "  task heading could not be resolved"]
    if len(matches) > 1:
        return ["", "Dependencies: unevaluated", "  duplicate task ID"]
    result = report.results[matches[0]]
    lines = ["", f"Dependencies: {result.status}"]
    lines.extend(f"  {reason}" for reason in result.reasons)
    for heading, indices in (("Prerequisites", result.prerequisites),
                             ("Dependents", result.dependents)):
        lines.append(f"  {heading}:")
        lines.extend(
            f"    {report.entries[i].title} (line {report.entries[i].heading_span.start_line + 1})"
            for i in indices
        )
        if not indices:
            lines.append("    none")
    lines.append(f"  {len(result.open_subtasks)} open subtasks (structural blocking off)")
    if result.ordered_predecessors:
        lines.append("  Unfinished ordered predecessors (informational):")
        lines.extend(f"    {report.entries[i].title}" for i in result.ordered_predecessors)
    return lines


@dataclass(frozen=True)
class DependencyLink:
    """One prerequisite or dependent, as the task UI shows it.

    ``task_id`` is set only when the heading is an ortask task that the task UI
    can open: the task's ``ref``, which is its identifier when unique and its
    ``lLINE`` selector otherwise. A heading outside the task scope has none.
    """

    line_num: int
    state: str | None
    text: str
    task_id: str | None
    complete: bool | None


@dataclass(frozen=True)
class TaskDependencies:
    status: str
    reasons: tuple[str, ...]
    prerequisites: tuple[DependencyLink, ...]
    dependents: tuple[DependencyLink, ...]
    problems: tuple[str, ...]

    @property
    def has_details(self) -> bool:
        """Whether there is anything to show beyond a plain ``ready``."""
        return bool(self.prerequisites or self.dependents or self.status != "ready")


def dependencies_by_line(text: str) -> dict[int, TaskDependencies]:
    """Every heading's explicit-dependency status, keyed by heading line.

    Structural blocking stays off, matching ``ort show``.
    """
    report = inspect_dependencies(text)
    tasks_by_line = {task.line_num: task for task in orglib.parse(text).tasks()}

    def link(index: int) -> DependencyLink:
        entry = report.entries[index]
        line_num = entry.heading_span.start_line
        task = tasks_by_line.get(line_num)
        if task is not None:
            return DependencyLink(
                line_num, task.state, f"{display_id(task)} {task.text}", task.ref,
                report.completion[index],
            )
        state = report.states[index]
        title = entry.title
        if state is not None:
            title = title[len(state):].strip()
        return DependencyLink(line_num, state, title, None, report.completion[index])

    return {
        report.entries[result.entry].heading_span.start_line: TaskDependencies(
            status=result.status,
            reasons=result.reasons,
            problems=result.problems,
            prerequisites=tuple(link(i) for i in result.prerequisites),
            dependents=tuple(link(i) for i in result.dependents),
        )
        for result in report.results
    }
