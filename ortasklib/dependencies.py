"""Pure, within-file dependency inspection and blocker edits."""

from __future__ import annotations

import re
from dataclasses import dataclass

import orglib
from orglib.syntax import HEADING_RE, TASK_STATES, TERMINAL_STATES

from orglib.properties import PropertyValue, property_values, replace_properties

from .core import AmbiguousTask, TodoItem, display_id, find_by_id, line_ref, normalize_id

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
    local_problems: tuple[str, ...]
    explicit_targets: tuple[int | str, ...]


@dataclass(frozen=True)
class DependencyReport:
    entries: tuple[orglib.OutlineEntry, ...]
    states: tuple[str | None, ...]
    results: tuple[DependencyStatus, ...]
    completion: tuple[bool | None, ...]
    #: File-level keyword problems; while any exist, no state counts as done.
    workflow_errors: tuple[str, ...] = ()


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
    explicit_targets: list[list[int | str]] = [[] for _ in entries]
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
                    explicit_targets[i].append(word)
                    errors[i].append(
                        f"{'missing or outside this file' if not targets else 'duplicate'} Org ID: {word}"
                    )
                else:
                    explicit_targets[i].append(targets[0])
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
            tuple(dict.fromkeys(errors[i])), tuple(dict.fromkeys(explicit_targets[i])),
        ))
    return DependencyReport(
        entries, states, tuple(results), completion, tuple(dict.fromkeys(workflow_errors)),
    )



@dataclass(frozen=True)
class RoadmapStep:
    ref: str
    title: str
    state: str | None
    line: int | None
    needed_by: tuple[str, ...]
    goal: bool = False
    unresolved: bool = False

    def description(self) -> str:
        why = ["goal"] if self.goal else []
        if self.needed_by:
            why.append("needed by " + ", ".join(self.needed_by))
        heading = f"{self.ref} {self.title}"
        return f"{heading} ({'; '.join(why)})" if why else heading


@dataclass(frozen=True)
class Roadmap:
    goals: tuple[str, ...]
    steps: tuple[RoadmapStep, ...]
    warnings: tuple[str, ...]
    omitted_finished: int
    not_on_roadmap: int | None

    @property
    def complete(self) -> bool:
        return not self.warnings

    @property
    def summary(self) -> str:
        if not self.goals:
            return "No open :goal: tasks"
        heading = "Work order" if self.complete else "Incomplete roadmap"
        return f"{heading} · {self.omitted_finished} finished prerequisite(s) omitted"


def trace_roadmap(
    text: str, goal_refs: tuple[str, ...] = (), *, include_done: bool = False,
) -> Roadmap:
    """Plan one file's work in prerequisite-first order without editing it."""
    report = inspect_dependencies(text)
    tasks = orglib.parse(text).tasks()
    by_line = {task.line_num: task for task in tasks}
    indices = {entry.heading_span.start_line: i for i, entry in enumerate(report.entries)}

    def goal_order(task: TodoItem) -> tuple[str, tuple[str | int, ...]]:
        priority = task.priority or "Z"
        parts = re.split(r"(\d+)", display_id(task))
        return priority, tuple(int(part) if i % 2 else part for i, part in enumerate(parts))

    if goal_refs:
        goal_tasks = []
        for ref in goal_refs:
            task = find_by_id(tasks, normalize_id(ref))
            if task is None:
                raise ValueError(f"Task {ref} not found")
            goal_tasks.append(task)
    else:
        goal_tasks = sorted(
            (task for task in tasks if task.state not in TERMINAL_STATES
             and "goal" in (task.tags or "").split(":")),
            key=goal_order,
        )
    goals = tuple(dict.fromkeys(indices[task.line_num] for task in goal_tasks))
    goal_set = set(goals)

    # A grouping heading can sit between a task and its nearest task parent.
    children: dict[int, list[int]] = {}
    for i, entry in enumerate(report.entries):
        if report.states[i] is None:
            continue
        parent = next((a for a in reversed(entry.ancestors) if report.states[a] is not None), None)
        if parent is not None:
            children.setdefault(parent, []).append(i)

    def ref_for(node: int | str) -> str:
        if isinstance(node, str):
            return node
        line = report.entries[node].heading_span.start_line
        task = by_line.get(line)
        return task.ref if task is not None else line_ref(line)

    warnings = list(report.workflow_errors) if goals else []
    needed_by: dict[int | str, dict[str, None]] = {}
    order: list[int | str] = []
    done: set[int | str] = set()
    omitted: set[int] = set()
    visiting: set[int | str] = set()
    path: list[int | str] = []
    for goal in goals:
        stack: list[tuple[int | str, int | None, bool]] = [(goal, None, False)]
        while stack:
            node, parent, leaving = stack.pop()
            if leaving:
                path.pop()
                visiting.remove(node)
                done.add(node)
                order.append(node)
                continue
            if (isinstance(node, int) and node not in goal_set and not include_done
                    and report.completion[node] is True):
                omitted.add(node)
                continue
            if parent is not None:
                needed_by.setdefault(node, {})[ref_for(parent)] = None
            if node in done:
                continue
            if node in visiting:
                cycle = (*path[path.index(node):], node)
                warnings.append("Dependency cycle: " + " → ".join(map(ref_for, cycle)))
                continue
            if isinstance(node, str):
                done.add(node)
                order.append(node)
                continue

            ref = ref_for(node)
            status = report.results[node]
            warnings.extend(f"{ref}: {problem}" for problem in status.local_problems)
            if report.completion[node] is None and not report.workflow_errors:
                warnings.append(f"{ref}: no declared TODO state")
            visiting.add(node)
            path.append(node)
            stack.append((node, parent, True))
            targets = dict.fromkeys((*status.explicit_targets, *children.get(node, ())))
            stack.extend((target, node, False) for target in reversed(targets))

    def make_step(node: int | str) -> RoadmapStep:
        parents = tuple(needed_by.get(node, ()))
        if isinstance(node, str):
            return RoadmapStep(node, "Unresolved Org ID", None, None, parents, unresolved=True)
        entry = report.entries[node]
        line = entry.heading_span.start_line
        task = by_line.get(line)
        state = report.states[node]
        title = task.text if task is not None else entry.title
        if task is None and state is not None:
            title = title[len(state):].lstrip()
        return RoadmapStep(ref_for(node), title, state, line + 1, parents, node in goal_set)

    unplanned = sum(
        task.state not in TERMINAL_STATES and indices[task.line_num] not in done
        for task in tasks
    ) if not goal_refs else None
    return Roadmap(
        tuple(map(ref_for, goals)), tuple(map(make_step, order)),
        tuple(dict.fromkeys(warnings)), len(omitted), unplanned,
    )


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


#: Terminal keywords that mean the work was abandoned rather than finished.
ABANDONED_STATES = frozenset({"MOOT", "SUPERSEDED"})


@dataclass(frozen=True)
class CompletionLink:
    """One ``ids(...)`` reference that a completion should not pass silently.

    ``task_id`` is the prerequisite's ref when the task UI can open it;
    ``line_num`` is None when the Org ID resolves to no heading.
    """

    org_id: str
    text: str
    task_id: str | None
    line_num: int | None
    reason: str


@dataclass(frozen=True)
class CompletionCheck:
    """What completing one task would ignore, judged as Org with Edna would.

    ``unmet`` blockers would stop Org: completing anyway means removing them.
    ``abandoned`` prerequisites satisfy Org but deserve a look. ``problems``
    mean the blockers cannot be judged until fixed. ``open_subtasks`` is a note
    while structural blocking is off, never a reason to stop.
    """

    task_ref: str
    target: str
    unmet: tuple[CompletionLink, ...] = ()
    abandoned: tuple[CompletionLink, ...] = ()
    problems: tuple[str, ...] = ()
    open_subtasks: int = 0

    @property
    def needs_decision(self) -> bool:
        return bool(self.unmet or self.abandoned or self.problems)

    def lines(self) -> list[str]:
        """A plain-text explanation shared by ``ort`` and ``orti``."""
        lines = []
        if self.problems:
            lines.append(f"cannot check {self.task_ref}'s blockers; fix them first:")
            lines.extend(f"  {problem}" for problem in self.problems)
        if self.unmet:
            lines.append(f"{self.task_ref} is blocked by:")
            lines.extend(f"  {link.text} ({link.reason})" for link in self.unmet)
        if self.abandoned:
            lines.append(f"{self.task_ref} depends on abandoned work:")
            lines.extend(f"  {link.text}" for link in self.abandoned)
        if self.open_subtasks:
            noun = "subtask" if self.open_subtasks == 1 else "subtasks"
            lines.append(f"note: {self.task_ref} has {self.open_subtasks} open {noun}")
        return lines


def completion_check(text: str, ref: str, target: str) -> CompletionCheck:
    """Check one task's explicit blockers before it moves to ``target``.

    Only a move from an open state to a terminal one is checked, DONE and MOOT
    alike, because Edna blocks every done keyword. Only direct ``ids(...)``
    targets matter, as in Edna; cycles further along are reported elsewhere.
    Structural rules stay informational. Never writes.
    """
    doc = orglib.parse(text)
    task = find_by_id(doc.tasks(), ref)
    if task is None:
        raise ValueError(f"Task {ref} no longer exists")
    settings = doc.keyword_settings()
    terminal = TERMINAL_STATES | {
        name for declaration in settings.declarations for name in declaration.terminal
    }
    if target not in terminal or task.state in terminal:
        return CompletionCheck(ref, target)

    report = inspect_dependencies(text)
    index = next(
        i for i, entry in enumerate(report.entries)
        if entry.heading_span.start_line == task.line_num
    )
    problems = list(report.workflow_errors)
    words: list[str] = []
    values = report.entries[index].property_values("BLOCKER")
    if len(values) > 1:
        problems.append("duplicate BLOCKER property")
    elif values:
        words, error = _blockers(values[0])
        if error:
            problems.append(error)

    ids: dict[str, list[int]] = {}
    for i, entry in enumerate(report.entries):
        for value in entry.property_values("ID"):
            ids.setdefault(value, []).append(i)
    tasks_by_line = {item.line_num: item for item in doc.tasks()}
    unmet: list[CompletionLink] = []
    abandoned: list[CompletionLink] = []
    for word in dict.fromkeys(words):
        targets = ids.get(word, [])
        if len(targets) > 1:
            problems.append(f"duplicate Org ID: {word}")
            continue
        if not targets:
            unmet.append(CompletionLink(word, word, None, None, "missing or outside this file"))
            continue
        j = targets[0]
        line_num = report.entries[j].heading_span.start_line
        other = tasks_by_line.get(line_num)
        state = report.states[j]
        if other is not None:
            label = f"{other.state} {display_id(other)} {other.text}"
        else:
            label = report.entries[j].title
        link_ref = other.ref if other is not None else None
        complete = report.completion[j]
        if report.workflow_errors:
            continue
        if complete:
            if state in ABANDONED_STATES:
                abandoned.append(CompletionLink(word, label, link_ref, line_num, state))
            continue
        if state in TERMINAL_STATES:
            reason = f"{state} is not declared done in this file; ort repair declares it"
        elif complete is None:
            reason = "not a TODO heading, so Org never counts it done"
        else:
            reason = "unfinished"
        unmet.append(CompletionLink(word, label, link_ref, line_num, reason))
    return CompletionCheck(
        ref, target, tuple(unmet), tuple(abandoned),
        tuple(dict.fromkeys(problems)), len(report.results[index].open_subtasks),
    )


def remove_completion_blockers(text: str, ref: str, org_ids: list[str] | tuple[str, ...]) -> str:
    """Return ``text`` with ``org_ids`` dropped from ``ref``'s ``ids(...)``."""
    return BlockerEditor(text, "ortask").remove_ids(ref, list(org_ids))


class BlockerEditor:
    """Plan explicit blocker edits against one exact Org source snapshot."""

    def __init__(self, text: str, prefix: str) -> None:
        self.text = text
        self.prefix = re.sub(r"[^A-Za-z0-9_.-]+", "-", prefix).lstrip("._-") or "ortask"
        self.report = inspect_dependencies(text)
        self.tasks = {task.ref: task for task in orglib.parse(text).tasks()}
        self.indices = {
            entry.heading_span.start_line: index
            for index, entry in enumerate(self.report.entries)
        }
        self.tasks_by_index = {self.indices[task.line_num]: task for task in self.tasks.values()}
        self.ids: dict[str, list[int]] = {}
        self.references: dict[str, list[int]] = {}
        for index, entry in enumerate(self.report.entries):
            for value in entry.property_values("ID"):
                self.ids.setdefault(value, []).append(index)
            for value in entry.property_values("BLOCKER"):
                targets, _ = _blockers(value)
                for target in targets:
                    self.references.setdefault(target, []).append(index)

    def _index(self, ref: str) -> int:
        # A ref can also be an lLINE selector for a task that has since gained
        # an ID in the same unsaved edit.
        task = self.tasks.get(ref)
        if task is None:
            try:
                task = find_by_id(list(self.tasks.values()), ref)
            except AmbiguousTask as exc:
                raise ValueError(f"Task ID {ref} is shared; resolve it first") from exc
        if task is None:
            raise ValueError(f"Task {ref} no longer exists")
        return self.indices[task.line_num]

    def _blocker(self, index: int) -> tuple[PropertyValue | None, list[str]]:
        fields = property_values(self.report.entries[index])
        blockers = [field for field in fields if field.key.upper() == "BLOCKER"]
        if len(blockers) > 1:
            raise ValueError("Resolve duplicate BLOCKER properties in Properties first")
        if not blockers:
            return None, []
        targets, error = _blockers(blockers[0].value)
        if error:
            raise ValueError(error)
        return blockers[0], targets

    def _org_id(self, index: int, *, create: bool) -> tuple[str, bool]:
        entry = self.report.entries[index]
        ids = entry.property_values("ID")
        if ids:
            if len(ids) != 1 or self.ids[ids[0]] != [index]:
                raise ValueError("Resolve the prerequisite's duplicate Org ID first")
            if not _ID.fullmatch(ids[0]):
                raise ValueError("The prerequisite's Org ID cannot be used in ids(...)")
            return ids[0], False
        if not create:
            raise ValueError("The prerequisite has no Org ID")
        property_values(entry)
        task = self.tasks_by_index.get(index)
        if task is None or task.id is None or task.ref != task.id:
            raise ValueError("Assign the prerequisite a unique task ID first")
        org_id = f"{self.prefix}-{task.id}"
        if not _ID.fullmatch(org_id) or org_id in self.ids:
            raise ValueError(f"Cannot assign Org ID {org_id}; set a unique ID in Properties")
        return org_id, True

    def _check_cycle(self, dependent: int, prerequisite: int, org_id: str, create: bool) -> None:
        # A new ID can also resolve previously dangling links elsewhere in the file.
        sources = {dependent}
        if create:
            sources.update(self.references.get(org_id, ()))
        seen: set[int] = set()
        pending = [prerequisite]
        while pending:
            index = pending.pop()
            if index in sources:
                raise ValueError("This dependency would create a cycle")
            if index not in seen:
                seen.add(index)
                pending.extend(self.report.results[index].prerequisites)

    def _addition(
        self, dependent: int, prerequisite: int,
    ) -> tuple[PropertyValue | None, list[str], str, bool]:
        if dependent == prerequisite:
            raise ValueError("A task cannot depend on itself")
        field, targets = self._blocker(dependent)
        org_id, create = self._org_id(prerequisite, create=True)
        if org_id in targets:
            raise ValueError("These tasks are already linked in this direction")
        self._check_cycle(dependent, prerequisite, org_id, create)
        return field, targets, org_id, create

    def candidates(self, ref: str, *, add_dependent: bool) -> list[TodoItem]:
        origin = self._index(ref)
        if add_dependent:
            self._org_id(origin, create=True)
        else:
            self._blocker(origin)
        candidates = []
        for task in self.tasks.values():
            index = self.indices[task.line_num]
            try:
                if add_dependent:
                    self._addition(index, origin)
                else:
                    self._addition(origin, index)
            except ValueError:
                continue
            candidates.append(task)
        return candidates

    def edit(self, dependent_ref: str, prerequisite_ref: str, *, remove: bool = False) -> str:
        dependent = self._index(dependent_ref)
        prerequisite = self._index(prerequisite_ref)
        return self._edit(dependent, prerequisite, remove=remove)

    def remove_link(self, origin_ref: str, related_line: int, *, prerequisite: bool) -> str:
        """Remove a displayed link, including links to ordinary Org headings."""
        try:
            related = self.indices[related_line]
        except KeyError as exc:
            raise ValueError(f"Heading {line_ref(related_line)} no longer exists") from exc
        origin = self._index(origin_ref)
        if prerequisite:
            return self._edit(origin, related, remove=True)
        return self._edit(related, origin, remove=True)

    def _edit(self, dependent: int, prerequisite: int, *, remove: bool) -> str:
        if remove:
            field, targets = self._blocker(dependent)
            org_id, create = self._org_id(prerequisite, create=False)
            if org_id not in targets:
                raise ValueError("The selected dependency is no longer present")
            targets = [target for target in targets if target != org_id]
        else:
            field, targets, org_id, create = self._addition(dependent, prerequisite)
            targets.append(org_id)

        extra = {}
        if create:
            extra[prerequisite] = (
                *property_values(self.report.entries[prerequisite]),
                PropertyValue("ID", org_id),
            )
        return self._write_blocker(dependent, field, targets, extra)

    def remove_ids(self, dependent_ref: str, org_ids: list[str] | tuple[str, ...]) -> str:
        """Drop Org IDs from one task's ``ids(...)``, resolvable or not.

        The property goes when nothing is left. Prerequisites' ``:ID:`` stay.
        """
        dependent = self._index(dependent_ref)
        field, targets = self._blocker(dependent)
        if any(org_id not in targets for org_id in org_ids):
            raise ValueError("The selected dependency is no longer present")
        kept = [target for target in targets if target not in set(org_ids)]
        return self._write_blocker(dependent, field, kept, {})

    def _write_blocker(
        self,
        dependent: int,
        field: PropertyValue | None,
        targets: list[str],
        extra: dict[int, tuple[PropertyValue, ...]],
    ) -> str:
        entry = self.report.entries[dependent]
        fields = list(property_values(entry))
        if targets:
            suffix = " !done?" if field is not None and field.value.rstrip().endswith("!done?") else ""
            value = f"ids({' '.join(targets)}){suffix}"
            if field is None:
                fields.append(PropertyValue("BLOCKER", value))
            else:
                assert field.source is not None
                fields[field.source] = PropertyValue(field.key, value, field.source)
        else:
            assert field is not None and field.source is not None
            del fields[field.source]

        changes = {dependent: tuple(fields), **extra}
        text = self.text
        # Applying from the bottom keeps every earlier source span valid.
        for index in sorted(changes, reverse=True):
            text = replace_properties(text, self.report.entries[index], changes[index])
        return text
