"""Interactive task UI: the buffered task list and issue workspace.

Used by ``ortask.py -i`` for one local file and by ``projmgr.py -i`` for a
project selected from the registry. This module owns the task-side terminal UI;
project discovery and config resolution come from ``manager``, parsing and
editing from ``core``/``tasks``, and the bounded application shell from
``menu``.
"""

from __future__ import annotations

import dataclasses
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from textbuffer import (
    BufferChangedError,
    BufferTransaction,
    DiskSignature,
    ExternalFileChange,
    TextFileBuffer,
)

try:
    from prompt_toolkit.document import Document
    from prompt_toolkit.filters import Condition
    from prompt_toolkit.formatted_text import FormattedText
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout import (
        ConditionalContainer,
        Dimension,
        FormattedTextControl,
        HSplit,
        ScrollOffsets,
        VSplit,
        Window,
    )
    from prompt_toolkit.widgets import TextArea
except ImportError:  # pragma: no cover - optional interactive dependency
    Document = None
    Condition = None
    FormattedText = None
    KeyBindings = None
    Dimension = None
    ConditionalContainer = None
    FormattedTextControl = None
    HSplit = None
    ScrollOffsets = None
    VSplit = None
    Window = None
    TextArea = None

from . import comments, conversation, core, dependencies, keyvalueui, log as eventlog, menu, tasks, viewstate, viewui
import orglib
from orglib.properties import PropertyValue, property_values, replace_properties, validate_property
from .taskcreation import archive_path, can_create_tasks_section, default_reporter
from .manager import Project, canonical_org_file, friendly_path


DETAIL_LINE_LIMIT = 20
# Rows the Title, Body, and Subtasks fields take in a 20-row session.
WORKSPACE_FIELD_ROWS = 12
WORKSPACE_SUBTASK_HEIGHT = 5
DEPENDENCY_NOTES = dependencies.DEPENDENCY_NOTES
DEPENDENCY_HELP_NOTES = [
    ("[blocked]", "Waits for an unfinished prerequisite"),
    ("[?]", "Dependencies cannot be evaluated; open the task for why"),
]


@dataclass(frozen=True)
class MenuItem:
    label: str
    detail: str
    task: core.TodoItem | None = None
    line_num: int | None = None


def autosave_path_for(path: Path) -> Path:
    """Emacs-style auto-save sibling: ``todo.org`` -> ``#todo.org#``."""
    return path.parent / f"#{path.name}#"


# Callables told the path of every OrgBuffer save, so a front-end can learn
# what a whole interactive session wrote (``pmgr -i`` offers to commit it).
SAVE_LISTENERS: list = []


class OrgBuffer(TextFileBuffer):
    """In-memory editing buffer for one Org file, with Emacs-style auto-save.

    This compatibility adapter supplies Org line conversion, the Emacs-style
    auto-save name, ortask's atomic writer, and best-effort activity logging to
    the format-neutral :class:`textbuffer.TextFileBuffer` state machine.
    """

    def __init__(
        self,
        path: Path,
        *,
        project: str | None = None,
        registry: Path | None = None,
    ) -> None:
        self.project = project
        self.registry = registry
        super().__init__(
            path,
            autosave_path=autosave_path_for(path),
            atomic_write=core.atomic_write,
            on_save=self._record_save,
        )

    def apply(
        self,
        new_lines: list[str],
        *,
        description: str = "Edit Org file",
    ) -> bool:
        """Record one logical edit and refresh the auto-save file."""
        return self.apply_text(
            core.lines_to_text(new_lines),
            description=description,
        )

    def apply_text(
        self,
        text: str,
        *,
        description: str = "Edit Org file",
    ) -> bool:
        """Keep the historical Org-specific default transaction label."""
        return super().apply_text(text, description=description)

    def _record_save(self, previous: str, current: str, path: Path) -> None:
        for listener in SAVE_LISTENERS:
            listener(path)
        eventlog.record_task_edits(
            previous,
            current,
            path,
            project=self.project,
            registry=self.registry,
        )


def saved_message(buf: OrgBuffer, changed: bool = True) -> str:
    """The message after a save, warning when it left MOOT undeclared.

    Saving never adds a ``#+TODO:`` line itself; that is ``ort repair``'s job,
    and it asks first (t0023).
    """
    name = buf.path.name
    message = f"Saved changes to {name}" if changed else f"Saved {name} (unchanged)"
    missing = tasks.undeclared_terminal_states(buf.read())
    if missing:
        message += f" · {' and '.join(missing)} not declared; run ort repair"
    return message


def buffer_status(buf: OrgBuffer) -> str:
    """Shared header status for an interactive file-editing buffer."""
    count = buf.undo_count
    if buf.external_change is not None:
        alert = f"EXTERNAL CHANGE: {buf.external_change.summary}"
        if buf.dirty:
            noun = "edit" if count == 1 else "edits"
            return f"{alert} · FILE MODIFIED: {count} {noun}"
        return alert
    if buf.dirty:
        noun = "edit" if count == 1 else "edits"
        return f"FILE MODIFIED: {count} {noun}"
    if buf.can_undo:
        noun = "step" if count == 1 else "steps"
        return f"FILE CLEAN · Undo: {count} {noun}"
    if buf.can_redo:
        return "FILE CLEAN · Redo available"
    return ""


def _task_sort_key(item: core.TodoItem) -> int:
    """Interactive menus preserve the hierarchy by using Org file order."""
    return item.line_num


def _stable_sort_key(item: core.TodoItem) -> int:
    """Ordering for the highlight-bar selector.

    Same as :func:`_task_sort_key`: file order preserves Org hierarchy and keeps
    a task's row stable when its TODO/DONE state is toggled.
    """
    return item.line_num


def _read_only_headings(text: str) -> list[MenuItem]:
    items: list[MenuItem] = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not line.startswith("*"):
            continue
        stars, _, title = line.partition(" ")
        if not stars or any(ch != "*" for ch in stars):
            continue
        indent = "  " * max(len(stars) - 1, 0)
        items.append(MenuItem(f"{indent}{title.strip()}", "read-only org heading", line_num=i))
    return items


def load_menu_items(
    buf: OrgBuffer,
    include_done: bool = True,
    *,
    filter_mode: str | None = None,
    sort_key=_task_sort_key,
) -> list[MenuItem]:
    text = buf.read()
    task_items = core.parse_org(text)
    if task_items:
        # Clashing or missing identifiers are fine: every task is addressed by
        # its document-local ref (docs/identifiers.md).
        mode = _task_filter_mode(include_done, filter_mode)
        filtered = [
            task
            for task in task_items
            if task_state_matches(task.state, mode)
        ]
        return [
            MenuItem(
                label=f"[{task.state}] {core.display_id(task)} {task.text}",
                detail="ortask task",
                task=task,
                line_num=task.line_num,
            )
            for task in sorted(filtered, key=sort_key)
        ]
    return _read_only_headings(text)


def _filter_menu_items(
    items: list[MenuItem], filter_mode: str
) -> list[MenuItem]:
    mode = _task_filter_mode(True, filter_mode)
    if not any(item.task is not None for item in items):
        return items
    return [
        item
        for item in items
        if item.task is not None
        and task_state_matches(item.task.state, mode)
    ]


def _task_tree(
    items: list[MenuItem], org_text: str
) -> tuple[dict[str, str], dict[str, list[str]], dict[str, int]]:
    """Return parent, direct-child, and display-depth maps in Org order."""
    parent_ids: dict[str, str] = {}
    child_ids: dict[str, list[str]] = {}
    depths: dict[str, int] = {}
    tasks_by_line = {
        item.task.line_num: item.task
        for item in items
        if item.task is not None
    }
    heading_stack: list[tuple[int, str | None]] = []

    for line_num, line in enumerate(org_text.splitlines()):
        if not core.ORG_HEADING_RE.match(line):
            continue
        level = len(line) - len(line.lstrip("*"))
        while heading_stack and heading_stack[-1][0] >= level:
            heading_stack.pop()
        task = tasks_by_line.get(line_num)
        task_id = task.ref if task is not None else None
        if task_id is not None:
            parent_id = next(
                (
                    ancestor_id
                    for _, ancestor_id in reversed(heading_stack)
                    if ancestor_id is not None
                ),
                None,
            )
            if parent_id is None:
                depths[task_id] = 0
            else:
                parent_ids[task_id] = parent_id
                child_ids.setdefault(parent_id, []).append(task_id)
                depths[task_id] = depths[parent_id] + 1
        heading_stack.append((level, task_id))
    return parent_ids, child_ids, depths


def _include_task_ancestors(
    items: list[MenuItem], parent_ids: dict[str, str]
) -> set[str]:
    included = {item.task.ref for item in items if item.task is not None}
    for task_id in tuple(included):
        parent_id = parent_ids.get(task_id)
        while parent_id is not None:
            included.add(parent_id)
            parent_id = parent_ids.get(parent_id)
    return included


def _visible_task_items(
    items: list[MenuItem],
    included_ids: set[str],
    expanded_ids: set[str],
    parent_ids: dict[str, str],
) -> list[MenuItem]:
    visible: list[MenuItem] = []
    visible_ids: set[str] = set()
    for item in items:
        if item.task is None:
            visible.append(item)
            continue
        task_id = item.task.ref
        if task_id not in included_ids:
            continue
        parent_id = parent_ids.get(task_id)
        if parent_id is None or (
            parent_id in visible_ids and parent_id in expanded_ids
        ):
            visible.append(item)
            visible_ids.add(task_id)
    return visible


def _nearest_visible_task_id(
    selected_id: str | None,
    visible_ids: set[str],
    parent_ids: dict[str, str],
) -> str | None:
    while selected_id is not None:
        if selected_id in visible_ids:
            return selected_id
        selected_id = parent_ids.get(selected_id)
    return None


TASK_FILTER_ALL = "all"
TASK_FILTER_TODO = "todo"
TASK_FILTER_DONE = "done"
TASK_FILTERS = (TASK_FILTER_ALL, TASK_FILTER_TODO, TASK_FILTER_DONE)

#: The third position selects every terminal state, so it cannot be spelled
#: ``DONE``: a ``MOOT`` or ``SUPERSEDED`` task appears under it too. The badge
#: has one line to spend, so it says ``DONE+`` and contextual help names all
#: three.
TASK_FILTER_LABELS = {
    TASK_FILTER_ALL: "all",
    TASK_FILTER_TODO: "TODO",
    TASK_FILTER_DONE: "DONE+",
}
TASK_TERMINAL_FILTER_DESCRIPTION = ", ".join(sorted(core.TERMINAL_STATES))

#: Every order here is sibling-scoped: it reorders children within one parent
#: and never across parents, so the tree survives sorting. File order is the
#: default and the final tie-break, and it alone is not reversible — reversing
#: it would put children before the parents they belong to.
TASK_SORT_FILE = "file"
TASK_SORT_PRIORITY = "priority"
TASK_SORT_TITLE = "title"
TASK_SORTS = (TASK_SORT_FILE, TASK_SORT_PRIORITY, TASK_SORT_TITLE)

TASK_SORT_LABELS = {
    TASK_SORT_FILE: "File",
    TASK_SORT_PRIORITY: "Priority",
    TASK_SORT_TITLE: "Title",
}
TASK_SORT_DIRECTIONS = {
    TASK_SORT_PRIORITY: ("highest first", "lowest first"),
    TASK_SORT_TITLE: ("A-Z", "Z-A"),
}

TASK_VIEW_AXES = viewstate.ViewAxes(
    TASK_FILTERS,
    TASK_SORTS,
    TASK_FILTER_LABELS,
    TASK_SORT_LABELS,
    directions=TASK_SORT_DIRECTIONS,
    sort_noun=" order",
)


_TASK_PRIORITY_RANK = {"A": 0, "B": 1, "C": 2}


def _task_priority_rank(item: MenuItem) -> int:
    """Where one task's Org priority sorts. An unset cookie ranks last."""
    priority = item.task.priority if item.task is not None else None
    normalized = priority.upper() if priority else None
    if normalized in _TASK_PRIORITY_RANK:
        return _TASK_PRIORITY_RANK[normalized]
    if normalized is not None:
        return len(_TASK_PRIORITY_RANK)
    return len(_TASK_PRIORITY_RANK) + 1


def _task_title_key(item: MenuItem) -> str:
    return item.task.text.casefold() if item.task is not None else ""


TASK_SORT_KEYS = {
    TASK_SORT_PRIORITY: _task_priority_rank,
    TASK_SORT_TITLE: _task_title_key,
}


def sibling_ordered_items(
    items: list[MenuItem],
    parent_ids: dict[str, str],
    child_ids: dict[str, list[str]],
    view: viewstate.ViewState,
) -> list[MenuItem]:
    """Reorder siblings within each parent, never across parents.

    The task list is a tree rendered as a flat list, and every reader of that
    list — fold, tree navigation, ancestor inclusion — assumes a parent is
    immediately followed by its own subtree. A flat sort would satisfy none of
    them: children would end up above other families' parents. So this walks
    the tree depth-first and sorts only each sibling group, which leaves the
    shape intact and moves rows only among the rows they belong with.

    Source order is the final tie-break, and inversion applies to the chosen
    key alone, so equal siblings never shuffle.
    """
    primary = TASK_SORT_KEYS.get(view.sort)
    if primary is None:
        return list(items)
    if any(item.task is None for item in items):
        # Read-only headings have no tree to sort within.
        return list(items)

    by_id = {item.task.ref: item for item in items}
    order = lambda group: viewstate.order_by(
        group,
        primary=primary,
        tiebreak=lambda item: item.line_num,
        reverse=view.reverse,
    )

    ordered: list[MenuItem] = []
    pending = list(
        reversed(
            order([item for item in items if parent_ids.get(item.task.ref) is None])
        )
    )
    while pending:
        item = pending.pop()
        ordered.append(item)
        children = [
            by_id[child_id]
            for child_id in child_ids.get(item.task.ref, [])
            if child_id in by_id
        ]
        pending.extend(reversed(order(children)))
    return ordered


def task_state_matches(state: str, position: str) -> bool:
    """Whether one task state belongs in a filtered task list."""
    if position == TASK_FILTER_TODO:
        return state == "TODO"
    if position == TASK_FILTER_DONE:
        return state in core.TERMINAL_STATES
    if position == TASK_FILTER_ALL:
        return True
    raise ValueError(f"unknown filter position: {position}")


def _task_filter_mode(include_done: bool, filter_mode: str | None = None) -> str:
    if filter_mode is None:
        return TASK_FILTER_ALL if include_done else TASK_FILTER_TODO
    normalized = filter_mode.lower()
    if normalized not in TASK_FILTERS:
        raise ValueError(f"unknown task filter: {filter_mode}")
    return normalized


def task_view(
    include_done: bool, filter_mode: str | None = None
) -> viewstate.ViewState:
    """The task list's view state, seeded by ``--todo`` on the first render.

    The sort axis has one position until ``t0039.5`` gives the tree a
    sibling-scoped order, so nothing here offers ``s`` yet.
    """
    return TASK_VIEW_AXES.initial(_task_filter_mode(include_done, filter_mode))


def _next_task_filter(filter_mode: str) -> str:
    return viewstate.next_position(
        TASK_FILTERS, _task_filter_mode(True, filter_mode)
    )


def _task_filter_label(filter_mode: str) -> str:
    return task_view(True, filter_mode).filter_label


def _prompt_choice(
    count: int,
    *,
    allow_back: bool = True,
    allow_editor: bool = False,
    allow_filter: bool = False,
) -> str:
    suffix = "number"
    if allow_editor:
        suffix += ", e=open editor"
    if allow_filter:
        suffix += ", C-t=filter"
    if allow_back:
        suffix += ", Esc/b/q=back"
    else:
        suffix += ", Esc/b/q=exit"
    return menu.prompt_text(suffix).lower()


def _print_items(
    title: str,
    items: list[MenuItem],
    by_line: dict[int, dependencies.TaskDependencies] | None = None,
) -> None:
    print()
    print(title)
    for idx, item in enumerate(items, start=1):
        note = dependency_note(item, by_line)
        print(f"  {idx}. {item.label}{' ' + note if note else ''}")
    if not items:
        print("  (no items)")


def dependency_note(
    item: MenuItem,
    by_line: dict[int, dependencies.TaskDependencies] | None,
) -> str:
    """The task-list marker for a blocked or unevaluated open task, or ""."""
    if item.task is None or by_line is None:
        return ""
    if item.task.state in core.TERMINAL_STATES:
        return ""
    info = by_line.get(item.task.line_num)
    return DEPENDENCY_NOTES.get(info.status, "") if info is not None else ""


def _dashboard_row(
    idx: int,
    item: MenuItem,
    *,
    tree_depth: int | None = None,
    disclosure: str | None = None,
    note: str = "",
) -> menu.MenuRow:
    if item.task is None:
        return menu.MenuRow(idx, "ORG", item.label)
    priority = f" [#{item.task.priority}]" if item.task.priority else ""
    if tree_depth is None:
        indent = "  " * max(item.task.level - 2, 0)
        text = f"{indent}{core.display_id(item.task)}{priority} {item.task.text}"
        return menu.MenuRow(idx, item.task.state, text, note=note)
    text = f"{core.display_id(item.task)}{priority} {item.task.text}"
    return menu.MenuRow(
        idx,
        item.task.state,
        text,
        tree_depth=tree_depth,
        disclosure=disclosure,
        note=note,
    )


def _print_dashboard(
    title: str,
    org_file: Path,
    items: list[MenuItem],
    by_line: dict[int, dependencies.TaskDependencies] | None = None,
) -> None:
    rows = [
        _dashboard_row(idx, item, note=dependency_note(item, by_line))
        for idx, item in enumerate(items, start=1)
    ]
    menu.print_task_dashboard(title, org_file, rows)


def _context_lines(
    buf: OrgBuffer,
    item: MenuItem,
    limit: int = DETAIL_LINE_LIMIT,
) -> list[str]:
    if item.task:
        text = buf.read()
        items = core.parse_org(text)
        lines: list[str] = []
        selected = core.find_by_id(items, item.task.ref) or item.task
        for task in [selected, *core.descendant_items(items, selected, text.splitlines())]:
            lines.append(core.build_org_heading(task))
            lines.extend(task.body_lines)
        display_lines = lines[:limit]
        if len(lines) > limit:
            display_lines.append(
                f"... truncated {len(lines) - limit} more line(s)"
            )
        return display_lines

    lines = buf.read().splitlines()
    if item.line_num is None:
        return []
    start = item.line_num
    base_level = len(lines[start].split(" ", 1)[0])
    display_lines = [lines[start]]
    for line in lines[start + 1:]:
        if line.startswith("*"):
            level = len(line.split(" ", 1)[0])
            if level <= base_level:
                break
        display_lines.append(line)
    result = display_lines[:limit]
    if len(display_lines) > limit:
        result.append(
            f"... truncated {len(display_lines) - limit} more line(s)"
        )
    return result


def _show_context(buf: OrgBuffer, item: MenuItem) -> None:
    print()
    if item.task is not None:
        for line in dependencies.show_dependency_lines(buf.read(), item.task.ref):
            print(line)
        print()
    for line in _context_lines(buf, item):
        print(line)


@dataclass(frozen=True)
class _DependencyRow:
    status: str
    text: str
    link: dependencies.DependencyLink | None = None
    opens_properties: bool = False
    prerequisite: bool = False


def _dependency_rows(details: dependencies.TaskDependencies) -> list[_DependencyRow]:
    rows = []
    for problem in details.problems:
        local_blocker = problem.startswith("unsupported BLOCKER expression:") or (
            problem == "duplicate BLOCKER property"
        )
        text = f"Properties → BLOCKER: {problem}" if local_blocker else problem
        rows.append(_DependencyRow("PROBLEM", text, opens_properties=local_blocker))
    prerequisite_labels = {
        True: "Prerequisite (satisfied)",
        False: "Prerequisite (unfinished)",
        None: "Prerequisite (unknown)",
    }
    for links, prerequisite in ((details.prerequisites, True), (details.dependents, False)):
        for link in links:
            relation = prerequisite_labels[link.complete] if prerequisite else "Dependent"
            heading = link.text
            if link.task_id is None:
                heading += f" (Org heading, line {link.line_num + 1})"
            rows.append(_DependencyRow(
                link.state or "ORG", f"{relation} · {heading}", link,
                prerequisite=prerequisite,
            ))
    return rows


def _dependency_target(buf: OrgBuffer, row: _DependencyRow) -> MenuItem | None:
    if row.link is None or row.link.task_id is None:
        return None
    return next(
        (item for item in load_menu_items(buf) if item.line_num == row.link.line_num),
        None,
    )


def _direct_subtasks(buf: OrgBuffer, item: MenuItem) -> list[MenuItem]:
    if item.task is None:
        return []
    return [
        child
        for child in _descendant_subtasks(buf, item)
        if child.task is not None
        and child.task.level == item.task.level + 1
    ]


def _descendant_subtasks(buf: OrgBuffer, item: MenuItem) -> list[MenuItem]:
    if item.task is None:
        return []
    selected = item.task
    text = buf.read()
    lines = text.splitlines()
    subtree_end = len(lines)
    for line_num in range(selected.line_num + 1, len(lines)):
        line = lines[line_num]
        if not core.ORG_HEADING_RE.match(line):
            continue
        level = len(line.split(None, 1)[0])
        if level <= selected.level:
            subtree_end = line_num
            break
    children = [
        task
        for task in core.parse_org(text)
        if selected.line_num < task.line_num < subtree_end
        and task.level > selected.level
    ]
    return [
        MenuItem(
            label=f"[{task.state}] {core.display_id(task)} {task.text}",
            detail="ortask task",
            task=task,
            line_num=task.line_num,
        )
        for task in children
    ]


def _workspace_subtask_fragments(
    parent: core.TodoItem,
    subtasks: list[MenuItem],
    selected_index: int,
    *,
    active: bool,
) -> list[tuple[str, str]]:
    fragments: list[tuple[str, str]] = []
    if not subtasks:
        return [("class:dim", "  (none)\n")]
    selected_index = min(max(selected_index, 0), len(subtasks) - 1)
    for index, subtask in enumerate(subtasks):
        assert subtask.task is not None
        depth = max(subtask.task.level - parent.level - 1, 0)
        selected = index == selected_index
        state_style = (
            "class:status.todo"
            if subtask.task.state == "TODO"
            else (
                "class:status.done"
                if subtask.task.state in core.TERMINAL_STATES
                else "class:status.other"
            )
        )
        cursor = "▶ " if selected else "  "
        line = (
            f"{cursor}{subtask.task.state:<6}  {'  ' * depth}"
            f"{core.display_id(subtask.task)} {subtask.task.text}\n"
        )
        if selected:
            fragments.append(("[SetCursorPosition]", ""))
        if selected and active:
            selected_style = (
                "class:selected.todo"
                if subtask.task.state == "TODO"
                else (
                    "class:selected.done"
                    if subtask.task.state == "DONE"
                    else "class:selected.other"
                )
            )
            fragments.append((selected_style, line))
            continue
        fragments.append(("", cursor))
        fragments.append((state_style, f"{subtask.task.state:<6}"))
        fragments.append(
            (
                "",
                f"  {'  ' * depth}{core.display_id(subtask.task)} {subtask.task.text}\n",
            )
        )
    return fragments


class _TrackedRef:
    """A task ref that follows its task through buffer changes.

    Calling it returns the ref valid for the buffer's current text. A task that
    can no longer be found with confidence yields ``"l0"``, which never
    resolves, so edits report "no longer exists" instead of touching another
    heading.
    """

    LOST = "l0"

    def __init__(self, buf: OrgBuffer, ref: str) -> None:
        self._buf = buf
        self._ref: str | None = ref
        self._text = buf.read()

    def __call__(self) -> str:
        text = self._buf.read()
        if text != self._text:
            self._ref = core.remap_ref(self._text, text, self._ref)
            self._text = text
        return self._ref if self._ref is not None else self.LOST


def _open_editor(buf: OrgBuffer, line_num: int | None) -> None:
    argv = core.editor_argv(
        buf.path,
        None if line_num is None else line_num + 1,
    )
    if argv is None:
        print("VISUAL or EDITOR is not set")
        return
    # The external editor edits the real file, so flush any buffered changes
    # first, then re-read whatever it wrote back into the buffer.
    if buf.dirty:
        try:
            buf.save()
        except BufferChangedError as exc:
            print(exc)
            return
        print(f"saved pending changes to {buf.path.name} before opening the editor")
    subprocess.run(argv, check=False)
    buf.reload()


def _task_sort_compact(view: viewstate.ViewState) -> str:
    if view.sort == TASK_SORT_PRIORITY:
        return "prio↑" if view.reverse else "prio↓"
    if view.sort == TASK_SORT_TITLE:
        return "title↓" if view.reverse else "title↑"
    return "file"


def _task_view_compact_badge(view: viewstate.ViewState) -> str:
    return f"C-t:{view.filter_label} · s:{_task_sort_compact(view)}"


def _task_order_description(view: viewstate.ViewState) -> str:
    order = f"{view.sort_label}{view.axes.sort_noun}"
    if view.reverse:
        order = f"{order} ({view.direction_label})"
    return order


def _task_menu_instruction(view: viewstate.ViewState | str) -> str:
    # Takes the whole view, not just the filter: rebuilding one from the filter
    # would drop the order and direction, and the badge would quietly describe
    # a list that is not the one on screen.
    if isinstance(view, str):
        view = task_view(True, view)
    return (
        f"{_task_view_compact_badge(view)} · ↑↓/jk move · ↵/→ open · "
        "Tab fold · C-g help · v view · a add · ←/→ tree · S-Tab all · "
        "C-s save · C-/ undo · C-r redo · Esc/b/q/← back"
    )


_TOGGLE_MENU_ACTION = menu.MenuAction(
    "toggle", "Shift+←/→", "Cycle the highlighted task's state"
)
_RAISE_PRIORITY_ACTION = menu.MenuAction(
    "priority_up", "Shift+↑", "Raise the highlighted task's priority"
)
_LOWER_PRIORITY_ACTION = menu.MenuAction(
    "priority_down", "Shift+↓", "Lower the highlighted task's priority"
)
_PICK_PRIORITY_ACTION = menu.MenuAction(
    "priority", "p", "Choose the highlighted task's priority"
)
_EDIT_MENU_ACTION = menu.MenuAction(
    "edit", "e", "Open the highlighted task in the editor"
)
_FOLD_MENU_ACTION = menu.MenuAction(
    "fold", "Tab", "Expand or collapse the highlighted task"
)
_SAVE_MENU_ACTION = menu.MenuAction(
    "save", "C-s", "Save all buffered edits to the Org file"
)
_UNDO_MENU_ACTION = menu.MenuAction(
    "undo", "C-/", "Undo the most recent buffered task edit"
)
_REDO_MENU_ACTION = menu.MenuAction(
    "redo", "C-r", "Redo the most recently undone task edit"
)
_FILTER_MENU_DESCRIPTION = (
    "Cycle visibility (footer C-t:…): all, TODO, then "
    f"DONE+ ({TASK_TERMINAL_FILTER_DESCRIPTION})"
)
_SORT_MENU_DESCRIPTION = (
    "Cycle task ordering (footer s:…): File (file), Priority (prio↓/↑), "
    "Title (title↑/↓)"
)
TASK_MENU_ACTIONS = {
    "a": menu.MenuAction("add", "a", "Add a top-level TODO task (staged until C-s)"),
    "c-i": _FOLD_MENU_ACTION,
    "s-tab": menu.MenuAction(
        "fold_all", "Shift+Tab", "Expand all tasks or return to the overview"
    ),
    "right": menu.MenuAction(
        "tree_right", "Right", "Expand the task, or open it once it is expanded"
    ),
    "left": menu.MenuAction(
        "tree_left",
        "Left",
        "Collapse the task, move to its parent, or leave the list",
    ),
    "e": _EDIT_MENU_ACTION,
    "p": _PICK_PRIORITY_ACTION,
    "c-t": menu.MenuAction("filter", "C-t", _FILTER_MENU_DESCRIPTION),
    "s": menu.MenuAction("sort", "s", _SORT_MENU_DESCRIPTION),
    "v": menu.MenuAction("view", "v", "Open the view options screen"),
    "s-left": _TOGGLE_MENU_ACTION,
    "s-right": _TOGGLE_MENU_ACTION,
    "s-up": _RAISE_PRIORITY_ACTION,
    "s-down": _LOWER_PRIORITY_ACTION,
    "c-s": _SAVE_MENU_ACTION,
    "c-_": _UNDO_MENU_ACTION,
    "c-r": _REDO_MENU_ACTION,
}


def _task_menu_actions(view: viewstate.ViewState) -> dict[str, menu.MenuAction]:
    actions = dict(TASK_MENU_ACTIONS)
    actions["c-t"] = menu.MenuAction(
        "filter",
        "C-t",
        f"{_FILTER_MENU_DESCRIPTION} [now: {view.filter_label}]",
    )
    actions["s"] = menu.MenuAction(
        "sort",
        "s",
        f"{_SORT_MENU_DESCRIPTION} [now: {_task_order_description(view)}]",
    )
    return actions

def task_menu(
    project: Project,
    include_done: bool,
    *,
    dashboard: bool = True,
    registry: Path | None = None,
    filter_mode: str | None = None,
) -> None:
    """Open one project's task list.

    ``filter_mode`` names the starting visibility outright and wins over
    ``include_done``, which can only say "all" or "TODO" and so cannot express
    the third position.
    """
    org_file = canonical_org_file(project)
    if org_file is None:
        # A registered project need not have a task file yet; see
        # ``docs/projects.md``. There is simply nothing to open.
        print(f"{project.name}: no task file")
        return
    buf = OrgBuffer(
        org_file,
        project=project.name if registry is not None else None,
        registry=registry,
    )
    if menu.interactive_select_available():
        _interactive_task_menu(project, buf, include_done, filter_mode=filter_mode)
        return

    _maybe_recover(buf)
    while True:
        _numbered_task_menu(
            project, buf, include_done, dashboard=dashboard, filter_mode=filter_mode
        )
        # The menu loop returned, so the user is leaving this file's context.
        # If they Esc the save prompt, stay and re-enter the menu unsaved.
        if _resolve_buffer(buf):
            return


def recovery_text(buf: OrgBuffer) -> str | None:
    """Return distinct auto-save content and clean up an identical stale copy."""
    if not buf.autosave_path.exists():
        return None
    try:
        with buf.autosave_path.open(encoding="utf-8", newline="") as handle:
            recovered = handle.read()
    except OSError:
        return None
    if recovered == buf.read():
        buf.discard()  # stale but identical -> nothing to recover, clean it up
        return None
    return recovered


def _maybe_recover(buf: OrgBuffer) -> None:
    """Offer plain-mode recovery while preserving the safe three-way choice."""
    recovered = recovery_text(buf)
    if recovered is None:
        return
    name = buf.path.name
    auto = buf.autosave_path.name
    try:
        answer = menu.prompt_text(
            f"found unsaved changes for {name} in {auto}; "
            f"recover [y], discard [n], or keep for later [Enter]?"
        ).lower()
    except menu.ContextCancelled:
        answer = ""  # Esc -> keep for later
    if answer in ("y", "yes", "r", "recover"):
        buf.recover(recovered)
        print(f"recovered unsaved changes into the {name} buffer (not yet saved)")
    elif answer in ("n", "no", "d", "discard"):
        buf.discard()
        print(f"discarded the recovery data in {auto}")
    else:
        print(f"keeping {auto} for later (not recovered)")


def _resolve_buffer(buf: OrgBuffer) -> bool:
    """Prompt to save when leaving a file's editing context.

    Returns ``True`` when the exit may proceed (saved, discarded, or nothing was
    pending). Returns ``False`` when the user pressed ``Esc`` to stay in the
    still-running context without saving. Only an explicit ``n``/``no`` discards
    the pending edits; the default (``Enter``/``y``/``yes``) saves.
    """
    if not buf.dirty:
        return True
    name = buf.path.name
    try:
        answer = menu.prompt_text(f"{name} has been modified; save {name}? [Y/n]").lower()
    except menu.ContextCancelled:
        print(f"continuing to edit {name} (changes not saved)")
        return False
    if answer in ("n", "no"):
        buf.discard()
        print(f"discarded changes to {name}")
        return True
    try:
        buf.save()
    except BufferChangedError as exc:
        print(exc)
        return False
    print(f"saved {name}")
    return True


@dataclass(frozen=True)
class _CompletionOption:
    """One answer to t0056.4's "complete it anyway?" question."""

    status: str
    detail: str
    action: str  # "remove", "keep", "open", or "cancel"
    remove: tuple[str, ...] = ()
    link: dependencies.CompletionLink | None = None


def _completion_options(check: dependencies.CompletionCheck) -> list[_CompletionOption]:
    """Remove, keep (abandoned only), open, or cancel; never ignore an unmet blocker."""
    if check.problems:
        return [_CompletionOption("CANCEL", f"Leave {check.task_ref} unchanged", "cancel")]
    unmet = tuple(link.org_id for link in check.unmet)
    abandoned = tuple(link.org_id for link in check.abandoned)
    target = check.target
    options = []
    if unmet:
        noun = "dependency" if len(unmet) == 1 else "dependencies"
        options.append(_CompletionOption(
            "REMOVE", f"Remove the unmet {noun} and set {target}", "remove", unmet,
        ))
        if abandoned:
            options.append(_CompletionOption(
                "REMOVE ALL", f"Also remove the abandoned ones and set {target}",
                "remove", unmet + abandoned,
            ))
    else:
        options.append(_CompletionOption(
            "REMOVE", f"Remove the abandoned dependencies and set {target}",
            "remove", abandoned,
        ))
        options.append(_CompletionOption("KEEP", f"Keep them and set {target}", "keep"))
    options.extend(
        _CompletionOption("OPEN", link.text, "open", link=link)
        for link in check.unmet + check.abandoned if link.task_id is not None
    )
    options.append(_CompletionOption("CANCEL", f"Leave {check.task_ref} unchanged", "cancel"))
    return options


def _complete_task(buf: OrgBuffer, ref: str, target: str, remove: tuple[str, ...]) -> str:
    """Apply a state change and any blocker removals as one undoable edit."""
    text = buf.read()
    if remove:
        text = dependencies.remove_completion_blockers(text, ref, remove)
    new_lines = tasks.change_state(text, ref, target)
    description = f"Set {ref} state to {target}"
    if remove:
        description += f", removing blocker {', '.join(remove)}"
    buf.apply(new_lines if new_lines is not None else text.splitlines(), description=description)
    return description


def _completion_target(buf: OrgBuffer, link: dependencies.CompletionLink) -> MenuItem | None:
    return next(
        (item for item in load_menu_items(buf)
         if item.task is not None and item.task.ref == link.task_id),
        None,
    )


def _toggle_state(buf: OrgBuffer, item: MenuItem) -> None:
    """Cycle the selected task's keyword in the TODO/DONE ring (Emacs-style)."""
    if item.task is None:
        print("not an ortask task; cannot change state")
        return
    target = tasks.next_state(item.task.state)
    try:
        new_lines = tasks.change_state(buf.read(), item.task.ref, target)
    except tasks.TaskNotFound:
        new_lines = None
    if new_lines is not None:
        buf.apply(
            new_lines,
            description=f"Set {item.task.ref} state to {target}",
        )


def _refresh_item(buf: OrgBuffer, item: MenuItem) -> MenuItem:
    """Reload one task-backed menu item after an in-memory edit."""
    if item.task is None:
        return item
    current = core.find_by_id(core.parse_org(buf.read()), item.task.ref)
    if current is None:
        return item
    return MenuItem(
        label=f"[{current.state}] {core.display_id(current)} {current.text}",
        detail=item.detail,
        task=current,
        line_num=current.line_num,
    )


def _set_priority(buf: OrgBuffer, item: MenuItem, priority: str | None) -> None:
    if item.task is None:
        print("not an ortask task; cannot change priority")
        return
    try:
        new_lines = tasks.change_priority(buf.read(), item.task.ref, priority)
    except tasks.TaskNotFound:
        new_lines = None
    if new_lines is not None:
        description = (
            f"Set {item.task.ref} priority to {priority}"
            if priority is not None
            else f"Clear {item.task.ref} priority"
        )
        buf.apply(new_lines, description=description)


def _shift_priority(buf: OrgBuffer, item: MenuItem, direction: int) -> None:
    if item.task is None:
        print("not an ortask task; cannot change priority")
        return
    target = tasks.shift_priority(item.task.priority, direction)
    _set_priority(buf, item, target)


PRIORITY_OPTIONS = (
    ("A", "Highest priority"),
    ("B", "Medium priority"),
    ("C", "Lowest explicit priority"),
    (None, "No explicit priority"),
)
WORKSPACE_STATE_OPTIONS = tuple(
    state for state in core.TASK_STATES if state != "SUPERSEDED"
)


def _priority_picker(buf: OrgBuffer, item: MenuItem) -> None:
    if item.task is None:
        print("not an ortask task; cannot change priority")
        return
    current = item.task.priority
    while True:
        try:
            answer = menu.prompt_text(
                f"priority for {item.task.ref} [A/B/C/none; current {current or 'none'}]"
            ).strip().lower()
        except menu.ContextCancelled:
            return
        if answer in {"b", "q", ""}:
            return
        if answer in {"none", "-", "clear"}:
            _set_priority(buf, item, None)
            return
        if answer.upper() in tasks.PRIORITIES:
            _set_priority(buf, item, answer.upper())
            return
        print("priority must be A, B, C, or none")


def _mark_done(buf: OrgBuffer, item: MenuItem) -> None:
    if item.task is None:
        return
    ref = item.task.ref
    try:
        check = dependencies.completion_check(buf.read(), ref, "DONE")
    except ValueError:
        check = None
    remove: tuple[str, ...] = ()
    if check is not None and check.needs_decision:
        # t0056.4: the choice replaces the y/N confirmation.
        for line in check.lines():
            print(line)
        if check.problems:
            print(f"{ref} unchanged")
            return
        options = _completion_options(check)
        for index, option in enumerate(options, start=1):
            print(f"  {index}. {option.status} {option.detail}")
        try:
            choice = menu.prompt_text("number, Esc/b/q cancel").lower()
        except menu.ContextCancelled:
            choice = ""
        if not choice.isdigit() or not 1 <= int(choice) <= len(options):
            print("cancelled")
            return
        option = options[int(choice) - 1]
        if option.action == "cancel":
            print("cancelled")
            return
        if option.action == "open":
            assert option.link is not None
            target = _completion_target(buf, option.link)
            if target is not None:
                _numbered_focus_menu(buf, target)
            return
        remove = option.remove
    else:
        if check is not None and check.open_subtasks:
            print(check.lines()[-1])
        try:
            confirm = menu.prompt_text(f"mark {ref} DONE? [y/N]").lower()
        except menu.ContextCancelled:
            print("cancelled")
            return
        if confirm != "y":
            return
    try:
        _complete_task(buf, ref, "DONE", remove)
    except tasks.TaskNotFound:
        pass
    except ValueError as exc:
        print(exc)
        return
    print(f"marked {ref} DONE")


def _anchor_index(items: list[MenuItem], selected_id: str | None, fallback: int) -> int:
    """Index of the task with ``selected_id``; clamped ``fallback`` if it's gone.

    Keeps the highlight on the same task across reloads (e.g. after a toggle),
    so the bar does not drift to a neighbor (t0007).
    """
    if selected_id is not None:
        for i, item in enumerate(items):
            if item.task is not None and item.task.ref == selected_id:
                return i
    if not items:
        return 0
    return min(max(fallback, 0), len(items) - 1)


class InteractiveTaskController:
    """Build ortask views for one persistent bounded menu application."""

    def __init__(
        self,
        project: Project,
        buf: OrgBuffer,
        include_done: bool,
        *,
        filter_mode: str | None = None,
    ) -> None:
        self.project = project
        self.buf = buf
        self.view_state = task_view(include_done, filter_mode)
        self.expanded_task_ids: set[str] = set()
        # The text the current refs were taken from. Refs may be lLINE
        # selectors, so when the buffer changes they are carried forward
        # (core.remap_ref) instead of being reused against shifted lines.
        self._refs_text: str | None = None
        self.session: menu.InlineMenuSession | None = None
        self._dependency_cache: (
            tuple[str, dict[int, dependencies.TaskDependencies]] | None
        ) = None

    def _carry_refs(self, selected_id: str | None) -> str | None:
        """Bring held refs up to date with the buffer; return ``selected_id``'s."""
        text = self.buf.read()
        previous = self._refs_text
        self._refs_text = text
        if previous is None or previous == text:
            return selected_id
        self.expanded_task_ids = {
            new
            for old in self.expanded_task_ids
            if (new := core.remap_ref(previous, text, old)) is not None
        }
        return core.remap_ref(previous, text, selected_id)

    def _dependencies(self) -> dict[int, dependencies.TaskDependencies]:
        """Dependency status for the buffer's current text, cached per text.

        Read-only (t0056.2): buffered task-list edits count as soon as they are
        applied to the buffer, and nothing here writes.
        """
        text = self.buf.read()
        if self._dependency_cache is None or self._dependency_cache[0] != text:
            self._dependency_cache = (text, dependencies.dependencies_by_line(text))
        return self._dependency_cache[1]

    @staticmethod
    def action_keys() -> tuple[str, ...]:
        return tuple(dict.fromkeys((*TASK_MENU_ACTIONS, "a", "r", "d")))

    def run(self) -> None:
        session = menu.InlineMenuSession(
            self.initial_view(),
            action_keys=self.action_keys(),
            final_message=f"No changes to {self.buf.path.name}",
            exit_name="orti",
            exit_concerns=lambda: (self.exit_concern(),),
        )
        self.session = session
        self._push_recovery_view(session)
        session.run()
        if session.error:
            print(session.error, file=sys.stderr)

    def attach(self, session: menu.InlineMenuSession) -> None:
        """Push this task context onto an existing bounded session."""
        self.session = session
        session.push_view(self.initial_view())
        self._push_recovery_view(session)

    @property
    def filter_mode(self) -> str:
        """The active filter position, under the name the task list already uses."""
        return self.view_state.filter

    @filter_mode.setter
    def filter_mode(self, position: str) -> None:
        self.view_state = self.view_state.with_filter(position)

    def _buffer_status(self) -> str:
        return buffer_status(self.buf)

    def exit_concern(self) -> menu.ExitConcern:
        """Expose task drafts and buffered file state to the exit gateway."""
        workspaces: list[menu.WorkspaceView | menu.MenuView] = []
        if self.session is not None:
            workspaces = [
                view
                for view in self.session.views
                if isinstance(view, (menu.WorkspaceView, menu.MenuView))
                and view.exit_owner is self
                and view.exit_label
                and view.is_dirty is not None
                and view.is_dirty()
            ]

        dirty = self.buf.dirty or bool(workspaces)

        def prepare() -> menu.ExitActionResult:
            for workspace in workspaces:
                assert workspace.prepare_exit is not None
                result = workspace.prepare_exit()
                if not result.success:
                    return result
            change = self.buf.check_external_change(force=True)
            if change is not None:
                return menu.ExitActionResult(False, change.summary)
            return menu.ExitActionResult(True)

        def save() -> menu.ExitActionResult:
            try:
                self.buf.save()
            except BufferChangedError as exc:
                return menu.ExitActionResult(False, str(exc))
            for workspace in workspaces:
                assert workspace.mark_exit_saved is not None
                workspace.mark_exit_saved()
            return menu.ExitActionResult(True, saved_message(self.buf))

        def discard() -> menu.ExitActionResult:
            for workspace in workspaces:
                assert workspace.discard_exit is not None
                workspace.discard_exit()
            self.buf.discard()
            return menu.ExitActionResult(
                True,
                f"Discarded changes to {self.buf.path.name}",
            )

        return menu.ExitConcern(
            label=friendly_path(self.buf.path.resolve()),
            dirty=dirty,
            prepare=prepare if dirty else None,
            save=save if dirty else None,
            discard=discard if dirty else None,
        )

    def _save_buffer(self, session: menu.InlineMenuSession) -> None:
        """What ``C-s`` means everywhere in this task context, screens included."""
        changed = self.buf.dirty
        try:
            self.buf.save()
        except BufferChangedError as exc:
            session.set_transient_message(str(exc))
            return
        session.set_message(saved_message(self.buf, changed))

    def _completion_view(
        self,
        check: dependencies.CompletionCheck,
        on_choose: Callable[[menu.InlineMenuSession, _CompletionOption], None],
    ) -> menu.MenuView:
        """Ask how to complete a task whose blockers Org would enforce (t0056.4)."""
        options = _completion_options(check)

        def handle(session: menu.InlineMenuSession, result: menu.MenuResult) -> None:
            if result.action == "select" and result.index is not None:
                on_choose(session, options[result.index])

        return menu.MenuView(
            rows=[
                menu.MenuRow(index, option.status, option.detail)
                for index, option in enumerate(options, start=1)
            ],
            on_result=handle,
            title=f"Set {check.task_ref} {check.target}?",
            title_right=self._file_context(),
            preamble="\n".join(check.lines()),
            instruction="↑↓/jk · ↵ choose · Esc cancel",
            select_help="Choose how to handle the dependencies",
            back_help=f"Cancel; leave {check.task_ref} unchanged",
            selected_index=len(options) - 1,
        )

    def _open_completion_link(
        self, session: menu.InlineMenuSession, link: dependencies.CompletionLink | None,
    ) -> None:
        target = _completion_target(self.buf, link) if link is not None else None
        if target is None:
            session.set_transient_message("This heading has no task workspace")
            return
        session.push_view(self._focus_view(target))

    def _toggle_checked(
        self,
        session: menu.InlineMenuSession,
        item: MenuItem,
        refresh: Callable[[], None],
    ) -> None:
        """Toggle from the task list, asking first when blockers would be ignored."""
        if item.task is None:
            _toggle_state(self.buf, item)
            refresh()
            return
        ref = item.task.ref
        target = tasks.next_state(item.task.state)
        try:
            check = dependencies.completion_check(self.buf.read(), ref, target)
        except ValueError:
            check = None
        if check is None or not check.needs_decision:
            _toggle_state(self.buf, item)
            refresh()
            if check is not None and check.open_subtasks:
                session.set_message(check.lines()[-1])
            return
        if check.problems:
            session.set_transient_message(" · ".join(check.lines()))
            return

        def choose(inner: menu.InlineMenuSession, option: _CompletionOption) -> None:
            inner.pop_view()
            if option.action == "open":
                self._open_completion_link(inner, option.link)
                return
            if option.action == "cancel":
                inner.set_message(f"{ref} unchanged")
                return
            try:
                description = _complete_task(self.buf, ref, target, option.remove)
            except (ValueError, tasks.TaskNotFound) as exc:
                inner.set_transient_message(str(exc))
                return
            refresh()
            inner.set_message(f"{description} · Ctrl-S save · C-/ undo")

        session.push_view(self._completion_view(check, choose))

    def _file_context(self) -> str:
        return f"File: {friendly_path(self.buf.path.resolve())}"

    def initial_view(self) -> menu.MenuView:
        """Return the task-list root; startup notices are pushed above it."""
        return self._task_view()

    def _push_recovery_view(self, session: menu.InlineMenuSession) -> None:
        recovered = recovery_text(self.buf)
        if recovered is not None:
            session.push_view(self._recovery_view(recovered))

    def _recovery_view(self, recovered: str) -> menu.MenuView:
        name = self.buf.path.name
        auto = self.buf.autosave_path.name
        rows = [
            menu.MenuRow(1, "KEEP", f"Open {name} and preserve {auto} for later"),
            menu.MenuRow(2, "RECOVER", f"Load {auto} into the editing buffer"),
            menu.MenuRow(3, "DISCARD", f"Delete {auto} and open the saved file"),
        ]

        def finish(session: menu.InlineMenuSession, message: str) -> None:
            session.pop_view(message=message)

        def keep(session: menu.InlineMenuSession) -> None:
            finish(session, f"Keeping {auto} for later")

        def handle(
            session: menu.InlineMenuSession,
            result: menu.MenuResult,
        ) -> None:
            if result.action != "select" or result.index is None:
                return
            if result.index == 1:
                self.buf.recover(recovered)
                finish(session, f"Recovered {auto} into the buffer (not yet saved)")
            elif result.index == 2:
                self.buf.discard()
                finish(session, f"Discarded recovery data in {auto}")
            else:
                keep(session)

        def back(session: menu.InlineMenuSession) -> bool:
            session.set_outcome(f"Keeping {auto} for later")
            return True

        return menu.MenuView(
            rows=rows,
            on_result=handle,
            title=f"Unsaved changes found for {name}",
            title_right=self._file_context(),
            summary=f"Recovery file: {auto}",
            instruction="↑↓/jk · ↵ choose · Esc/b/q keep for later",
            select_help="Choose how to handle the recovery data",
            back_help="Keep recovery data and open the saved task list",
            on_back=back,
        )

    def _task_view(
        self,
        selected_id: str | None = None,
        fallback_index: int = 0,
    ) -> menu.MenuView:
        selected_id = self._carry_refs(selected_id)
        parent_ids: dict[str, str] = {}
        child_ids: dict[str, list[str]] = {}
        included_ids: set[str] = set()
        try:
            all_items = load_menu_items(
                self.buf,
                filter_mode="all",
                sort_key=_stable_sort_key,
            )
            matched_items = _filter_menu_items(all_items, self.filter_mode)
            parent_ids, child_ids, depths = _task_tree(
                all_items,
                self.buf.read(),
            )
            included_ids = _include_task_ancestors(matched_items, parent_ids)
            all_items = sibling_ordered_items(
                all_items, parent_ids, child_ids, self.view_state
            )
            items = _visible_task_items(
                all_items,
                included_ids,
                self.expanded_task_ids,
                parent_ids,
            )
        except ValueError as exc:
            items = []
            matched_items = []
            rows = [menu.MenuRow(1, "ERROR", str(exc))]
        else:
            by_line = self._dependencies()
            rows = []
            for index, item in enumerate(items, start=1):
                if item.task is None:
                    rows.append(_dashboard_row(index, item))
                    continue
                task_id = item.task.ref
                expandable = any(
                    child_id in included_ids
                    for child_id in child_ids.get(task_id, [])
                )
                disclosure = (
                    "▾" if task_id in self.expanded_task_ids else "▸"
                ) if expandable else " "
                rows.append(
                    _dashboard_row(
                        index,
                        item,
                        tree_depth=depths.get(task_id, 0),
                        disclosure=disclosure,
                        note=dependency_note(item, by_line),
                    )
                )
        count_rows = [
            _dashboard_row(index, item)
            for index, item in enumerate(matched_items, start=1)
        ]
        todo, done, total = menu.count_statuses(count_rows)
        visible_ids = {
            item.task.ref for item in items if item.task is not None
        }
        anchor_id = _nearest_visible_task_id(
            selected_id,
            visible_ids,
            parent_ids,
        )
        start_index = _anchor_index(items, anchor_id, fallback_index)

        def handle(
            session: menu.InlineMenuSession,
            result: menu.MenuResult,
        ) -> None:
            self._handle_task_result(
                session,
                items,
                parent_ids,
                child_ids,
                included_ids,
                result,
            )

        def resume(session: menu.InlineMenuSession) -> None:
            old_view = session.current_view
            index = old_view.selected_index
            task_id = self._task_id_at(items, index)
            session.replace_view(self._task_view(task_id, index))

        return menu.MenuView(
            rows=rows,
            on_result=handle,
            title=f"{self.project.name} tasks",
            title_right=self._file_context(),
            summary=f"Open: {todo}  Done: {done}  Total: {total}",
            instruction=_task_menu_instruction(self.view_state),
            actions=_task_menu_actions(self.view_state),
            select_help="Open the highlighted task's details",
            help_notes=DEPENDENCY_HELP_NOTES,
            selected_index=start_index,
            on_resume=resume,
            on_back=self._handle_task_back,
            status_text=self._buffer_status,
        )

    def _add_task_view(self) -> menu.TextInputView:
        def accept(session: menu.InlineMenuSession, title: str) -> None:
            if not title.strip() or any(char in title for char in "\r\n"):
                session.set_transient_message("Enter a nonempty, single-line task title")
                return
            title = title.strip()
            try:
                source = archive_path(self.buf.path)
                archived = source.read_text(encoding="utf-8") if source.exists() else ""
                text = self.buf.read()
                lines, new_id = tasks.add_task(
                    text,
                    title,
                    allow_create_section=can_create_tasks_section(self.buf.path, text),
                    reserved_ids=tasks.task_ids_in_headings(archived),
                    reporter=default_reporter(),
                )
            except tasks.MissingTasksSection:
                session.set_transient_message("No '* Tasks' section; add one explicitly first")
                return
            except (OSError, UnicodeError) as exc:
                session.set_transient_message(f"Cannot add task: {exc}")
                return
            self.buf.apply(lines, description=f"Add {new_id}: {title}")
            switched = self.filter_mode == TASK_FILTER_DONE
            if switched:
                self.filter_mode = TASK_FILTER_TODO
            session.pop_view()
            self._carry_refs(None)
            session.replace_view(self._task_view(new_id))
            message = f"Added {new_id} (unsaved)"
            if switched:
                message += " · showing open tasks"
            session.set_transient_message(message)

        return menu.TextInputView(
            "",
            accept,
            title="Add task",
            summary="Append a top-level TODO task to * Tasks; C-s saves it later",
            prompt="Title> ",
            accept_help="Stage the new task in the active buffer",
        )

    def _handle_task_back(self, session: menu.InlineMenuSession) -> bool:
        if not self.buf.dirty:
            return True
        session.push_view(self._save_view())
        return False

    def _save_view(self) -> menu.MenuView:
        name = self.buf.path.name
        rows = [
            menu.MenuRow(1, "SAVE", f"Write pending edits to {name}"),
            menu.MenuRow(2, "DISCARD", "Revert edits and remove the auto-save"),
            menu.MenuRow(3, "CONTINUE", "Return to the task list without leaving"),
        ]

        def handle(
            session: menu.InlineMenuSession,
            result: menu.MenuResult,
        ) -> None:
            if result.action != "select" or result.index is None:
                return
            if result.index == 2:
                session.pop_view()
                return
            if result.index == 0:
                try:
                    self.buf.save()
                except BufferChangedError as exc:
                    session.set_transient_message(str(exc))
                    return
                message = saved_message(self.buf)
            else:
                self.buf.discard()
                message = f"Discarded changes to {name}"
            session.pop_view()
            session.pop_view(message=message)

        return menu.MenuView(
            rows=rows,
            on_result=handle,
            title=f"Save changes to {name}?",
            title_right=self._file_context(),
            summary="The Org file has buffered edits",
            instruction="↑↓/jk · ↵ choose · Esc/b/q continue editing",
            select_help="Choose how to resolve the buffered edits",
            back_help="Continue editing without saving or discarding",
        )

    @staticmethod
    def _task_id_at(items: list[MenuItem], index: int | None) -> str | None:
        if index is None or not 0 <= index < len(items):
            return None
        task = items[index].task
        return task.ref if task is not None else None

    def _handle_task_result(
        self,
        session: menu.InlineMenuSession,
        items: list[MenuItem],
        parent_ids: dict[str, str],
        child_ids: dict[str, list[str]],
        included_ids: set[str],
        result: menu.MenuResult,
    ) -> None:
        index = result.index
        item = items[index] if index is not None and index < len(items) else None
        selected_id = self._task_id_at(items, index)
        fallback = index or 0

        if result.action == "add":
            session.push_view(self._add_task_view())
            return
        if result.action == "save":
            changed = self.buf.dirty
            try:
                self.buf.save()
            except BufferChangedError as exc:
                session.set_transient_message(str(exc))
                return
            session.replace_view(self._task_view(selected_id, fallback))
            session.set_outcome(saved_message(self.buf, changed))
            return
        if result.action in {"undo", "redo"}:
            description = (
                self.buf.undo()
                if result.action == "undo"
                else self.buf.redo()
            )
            if description is None:
                session.set_transient_message(f"Nothing to {result.action}")
                return
            session.replace_view(self._task_view(selected_id, fallback))
            verb = "Undid" if result.action == "undo" else "Redid"
            session.set_transient_message(f"{verb}: {description}")
            return

        if result.action == "fold_all":
            expandable_ids = set(child_ids)
            if not expandable_ids:
                session.set_transient_message("No task subtrees to expand")
                return
            if expandable_ids <= self.expanded_task_ids:
                self.expanded_task_ids.clear()
            else:
                self.expanded_task_ids.update(expandable_ids)
            session.replace_view(self._task_view(selected_id, fallback))
            return
        if result.action == "edit":
            line_num = item.line_num if item is not None else None
            self._suspend_for_editor(
                session,
                line_num,
                lambda: session.replace_view(
                    self._task_view(selected_id, fallback)
                ),
            )
            return
        if result.action == "filter":
            self.view_state = self.view_state.next_filter()
            session.replace_view(self._task_view(selected_id, fallback))
            return
        if result.action == "sort":
            self.view_state = self.view_state.next_sort()
            session.replace_view(self._task_view(selected_id, fallback))
            session.set_transient_message(f"Order: {self.view_state.sort_label}")
            return
        if result.action == "view":
            def apply_view(
                _inner: menu.InlineMenuSession, revised: viewstate.ViewState
            ) -> None:
                # The list below rebuilds from this on resume; nothing to redraw
                # while the screen covers it.
                self.view_state = revised

            session.push_view(
                viewui.view_options_screen(
                    self.view_state,
                    apply_view,
                    title=f"View options: {self.project.name} tasks",
                    save=self._save_buffer,
                    save_help=f"Save the entire {self.buf.path.name} file",
                    title_right=self._file_context(),
                )
            )
            return
        if item is None:
            return
        if result.action in {"fold", "tree_left", "tree_right"}:
            if item.task is None:
                if result.action == "tree_right":
                    # A bare heading has nothing to expand, so Right opens it
                    # the way Enter does.
                    session.push_view(self._focus_view(item))
                    return
                if result.action == "tree_left":
                    # Nothing to collapse, and a heading has no parent task to
                    # rise to, so Left leaves the list the way Back does.
                    session.pop_view()
                    return
                session.set_transient_message(
                    "This Org heading has no task subtree"
                )
                return
            task_id = item.task.ref
            children = [
                child_id
                for child_id in child_ids.get(task_id, [])
                if child_id in included_ids
            ]
            if result.action == "fold":
                if not children:
                    session.set_transient_message(
                        f"{task_id} has no visible subtasks"
                    )
                    return
                if task_id in self.expanded_task_ids:
                    self.expanded_task_ids.remove(task_id)
                else:
                    self.expanded_task_ids.add(task_id)
                session.replace_view(self._task_view(task_id, fallback))
                return
            if result.action == "tree_right":
                if children and task_id not in self.expanded_task_ids:
                    self.expanded_task_ids.add(task_id)
                    session.replace_view(self._task_view(task_id, fallback))
                    return
                # Nothing left to expand — a leaf, or a parent already showing
                # its children — so Right opens the task instead. Down still
                # reaches the first child, which is the next visible row.
                session.push_view(self._focus_view(item))
                return
            if task_id in self.expanded_task_ids and children:
                self.expanded_task_ids.remove(task_id)
                target_id = task_id
            else:
                target_id = parent_ids.get(task_id)
            if target_id is None:
                # Nothing left to ascend to inside the list, so Left keeps
                # rising and leaves it, the way Back does. Under ptui that
                # lands on the project browser; in a standalone orti the task
                # list is the top level, so it exits through the same gateway
                # C-x uses, save prompt included.
                session.pop_view()
                return
            session.replace_view(self._task_view(target_id, fallback))
            return
        if result.action == "toggle":
            self._toggle_checked(
                session, item,
                lambda: session.replace_view(self._task_view(selected_id, fallback)),
            )
        elif result.action == "priority_up":
            _shift_priority(self.buf, item, 1)
            session.replace_view(self._task_view(selected_id, fallback))
        elif result.action == "priority_down":
            _shift_priority(self.buf, item, -1)
            session.replace_view(self._task_view(selected_id, fallback))
        elif result.action == "priority" and item.task is not None:
            session.push_view(self._priority_view(item))
        elif result.action == "select":
            session.push_view(self._focus_view(item))

    def _focus_view(
        self,
        item: MenuItem,
    ) -> menu.InlineView:
        item = _refresh_item(self.buf, item)
        if item.task is None:
            rows = [menu.MenuRow(1, "EDIT", "Open heading in external editor")]

            def handle_heading(
                session: menu.InlineMenuSession,
                result: menu.MenuResult,
            ) -> None:
                if result.action not in {"select", "edit"}:
                    return
                self._suspend_for_editor(
                    session,
                    item.line_num,
                    lambda: session.replace_view(self._focus_view(item)),
                )

            return menu.MenuView(
                rows=rows,
                on_result=handle_heading,
                title="Org heading",
                title_right=self._file_context(),
                summary=item.label,
                instruction="↵/e editor · C-g help · Esc/b/q back",
                actions={"e": _EDIT_MENU_ACTION},
                select_help="Open this heading in the external editor",
            )

        assert all(
            dependency is not None
            for dependency in (
                FormattedText,
                FormattedTextControl,
                HSplit,
                ScrollOffsets,
                Window,
                VSplit,
                TextArea,
                Document,
                Condition,
            )
        )
        # The open task's session identity: its ref, carried forward whenever the
        # buffer changes so an lLINE ref never lands on a different heading.
        task_ref = _TrackedRef(self.buf, item.task.ref)
        workspace: menu.WorkspaceView | None = None
        dependencies_focus_index = 2
        properties_focus_index = 3
        title_focus_index = 4
        body_focus_index = 5
        metadata = tasks.task_metadata(self.buf.read(), task_ref())
        task_exists = True

        def field_is_editing(focus_index: int) -> bool:
            return (
                workspace is not None
                and workspace.editing_index == focus_index
            )

        def field_style(focus_index: int) -> str:
            if workspace is None or workspace.focused_index != focus_index:
                return ""
            return (
                "class:field.editing"
                if field_is_editing(focus_index)
                else "class:choice.focused"
            )

        title_area = TextArea(
            text=item.task.text,
            multiline=False,
            wrap_lines=False,
            height=1,
            dont_extend_height=True,
            read_only=Condition(lambda: not field_is_editing(title_focus_index)),
        )
        title_area.window.always_hide_cursor = Condition(
            lambda: not field_is_editing(title_focus_index)
        )
        title_area.window.style = lambda: field_style(title_focus_index)
        title_area.buffer.cursor_position = len(title_area.text)
        # An imported description is shown without its fixed-width ": "
        # prefixes, which are Org delimiters for Emacs readers (t0066).
        body_shown, body_frame = conversation.body_view(metadata.prose_lines)
        body_area = TextArea(
            text=body_shown,
            multiline=True,
            # Wrapping is display-only. A body line stays one line in the Org
            # file however it is shown here, so only an explicit newline —
            # Enter, while editing — ever adds one.
            wrap_lines=True,
            scrollbar=True,
            read_only=Condition(lambda: not field_is_editing(body_focus_index)),
        )
        body_area.window.always_hide_cursor = Condition(
            lambda: not field_is_editing(body_focus_index)
        )
        body_area.window.style = lambda: field_style(body_focus_index)
        # The body deliberately keeps the cursor on its first line. The window
        # scrolls to wherever the cursor is, so parking it at the end would
        # open a long body at its tail and hide the beginning.
        draft: dict[str, str | None] = {
            "state": item.task.state,
            "priority": item.task.priority,
        }
        baseline = {
            "title": title_area.text,
            "body": body_area.text,
            "state": draft["state"],
            "priority": draft["priority"],
        }
        completion_choice: tuple[dependencies.CompletionCheck, tuple[str, ...]] | None = None
        pending_completion: dependencies.CompletionCheck | None = None

        def decision_key(check: dependencies.CompletionCheck) -> tuple:
            def links(items: tuple[dependencies.CompletionLink, ...]) -> tuple:
                return tuple((link.org_id, link.task_id, link.reason) for link in items)

            return check.target, links(check.unmet), links(check.abandoned)

        def completion_removal(
            check: dependencies.CompletionCheck,
        ) -> tuple[str, ...] | None:
            """Return approved removals only while the completion decision still matches."""
            if not check.needs_decision:
                return ()
            if check.problems or completion_choice is None:
                return None
            approved, remove = completion_choice
            return remove if decision_key(approved) == decision_key(check) else None

        descendant_subtasks = _descendant_subtasks(self.buf, item)
        subtask_focus_index = 6 if descendant_subtasks else None
        # Comments is the last field; Enter unfolds the thread below it (t0067).
        comments_focus_index = 7 if descendant_subtasks else 6
        selected_subtask_id = [
            descendant_subtasks[0].task.ref
            if descendant_subtasks and descendant_subtasks[0].task is not None
            else None
        ]
        selected_subtask_fallback = [0]

        def current_subtasks() -> list[MenuItem]:
            return descendant_subtasks

        def selected_subtask_index(subtasks: list[MenuItem]) -> int:
            if not subtasks:
                selected_subtask_id[0] = None
                selected_subtask_fallback[0] = 0
                return 0
            for index, subtask in enumerate(subtasks):
                if (
                    subtask.task is not None
                    and subtask.task.ref == selected_subtask_id[0]
                ):
                    selected_subtask_fallback[0] = index
                    return index
            index = min(selected_subtask_fallback[0], len(subtasks) - 1)
            assert subtasks[index].task is not None
            selected_subtask_id[0] = subtasks[index].task.ref
            selected_subtask_fallback[0] = index
            return index

        def set_selected_subtask(subtasks: list[MenuItem], index: int) -> None:
            if not subtasks:
                return
            index = min(max(index, 0), len(subtasks) - 1)
            assert subtasks[index].task is not None
            selected_subtask_id[0] = subtasks[index].task.ref
            selected_subtask_fallback[0] = index

        def is_dirty() -> bool:
            return (
                title_area.text != baseline["title"]
                or body_area.text != baseline["body"]
                or draft["state"] != baseline["state"]
                or draft["priority"] != baseline["priority"]
            )

        def reset_control(control, text: str) -> None:
            # Clearing the undo history should not move the reader, so keep the
            # cursor where it is, clamped to whatever text remains.
            cursor = min(control.buffer.cursor_position, len(text))
            control.buffer.reset(Document(text, cursor_position=cursor))

        def reset_workspace_undo() -> None:
            reset_control(title_area, title_area.text)
            reset_control(body_area, body_area.text)

        def discard_workspace_edits() -> None:
            nonlocal completion_choice
            completion_choice = None
            reset_control(title_area, baseline["title"])
            reset_control(body_area, baseline["body"])
            draft["state"] = baseline["state"]
            draft["priority"] = baseline["priority"]

        def label(text: str):
            return Window(
                FormattedTextControl(
                    FormattedText([("class:field.label", text)])
                ),
                height=1,
                always_hide_cursor=True,
            )

        def compact_choice(
            label_text: str,
            key: str,
            focus_index: int,
            width: int,
        ):
            def render():
                value = draft[key] or "none"
                text = f" {label_text} [{value}] "
                focused = (
                    workspace is not None
                    and workspace.focused_index == focus_index
                )
                if focused:
                    style = (
                        "class:field.editing"
                        if field_is_editing(focus_index)
                        else "class:choice.focused"
                    )
                    fragments = [(style, text)]
                else:
                    fragments = [
                        ("class:field.label", f" {label_text} "),
                        ("", f"[{value}] "),
                    ]
                return FormattedText(
                    [
                        ("[SetCursorPosition]", ""),
                        *fragments,
                    ]
                )

            return Window(
                FormattedTextControl(
                    render,
                    focusable=True,
                    show_cursor=False,
                ),
                width=width,
                height=1,
                dont_extend_width=True,
                always_hide_cursor=True,
            )

        def compact_button(
            label_text: str | Callable[[], str],
            focus_index: int,
            width: int,
            warning: Callable[[], bool] | None = None,
        ):
            def render():
                shown = label_text() if callable(label_text) else label_text
                text = f"[ {shown} ]"
                focused = (
                    workspace is not None
                    and workspace.focused_index == focus_index
                )
                style = "class:field.label"
                if focused:
                    style = "class:choice.focused"
                elif warning is not None and warning():
                    style = "class:status.todo bold"
                return FormattedText(
                    [
                        ("[SetCursorPosition]", ""),
                        (style, text),
                    ]
                )

            return Window(
                FormattedTextControl(
                    render,
                    focusable=True,
                    show_cursor=False,
                ),
                width=width,
                height=1,
                dont_extend_width=True,
                always_hide_cursor=True,
            )

        def subtask_panel():
            def render():
                subtasks = current_subtasks()
                selected_index = selected_subtask_index(subtasks)
                active = (
                    workspace is not None
                    and workspace.focused_index == subtask_focus_index
                )
                return FormattedText(
                    _workspace_subtask_fragments(
                        item.task,
                        subtasks,
                        selected_index,
                        active=active,
                    )
                )

            return Window(
                FormattedTextControl(
                    render,
                    focusable=bool(descendant_subtasks),
                    show_cursor=False,
                ),
                height=lambda: min(
                    max(len(current_subtasks()), 1), WORKSPACE_SUBTASK_HEIGHT
                ),
                wrap_lines=False,
                scroll_offsets=ScrollOffsets(top=1, bottom=1),
                always_hide_cursor=True,
            )

        state_control = compact_choice("State", "state", 0, 15)
        priority_control = compact_choice("Priority", "priority", 1, 18)
        subtask_control = subtask_panel()

        def current_dependencies() -> dependencies.TaskDependencies | None:
            return self._dependencies().get(metadata.heading_line) if task_exists else None

        def dependency_status() -> str:
            details = current_dependencies()
            if details is None:
                return "unevaluated"
            return details.status if details.has_details else "none"

        def dependency_button_label() -> str:
            details = current_dependencies()
            if details is not None and details.status == "unevaluated" and any(
                link.complete is False for link in details.prerequisites
            ):
                return "Deps blocked ?"
            return f"Deps {dependency_status()}"

        dependencies_control = compact_button(
            dependency_button_label,
            dependencies_focus_index,
            20,
            warning=lambda: dependency_status() in {"blocked", "unevaluated"},
        )

        def properties_button_label() -> str:
            if metadata.errors:
                return "Properties !"
            return f"Properties ({metadata.property_count})"

        properties_control = compact_button(
            properties_button_label,
            properties_focus_index,
            20,
        )

        # While Comments is open, the whole task reads as one scrolling
        # document: title, description, subtasks, comments, local notes (t0068).
        thread: dict = {"folded": set(), "count": 0, "lines": [], "top": 0, "selected": None}

        def comments_open() -> bool:
            return (
                workspace is not None
                and workspace.editing_index == comments_focus_index
            )

        def task_conversation() -> conversation.Conversation | None:
            try:
                return conversation.read(self.buf.read(), task_ref())
            except (tasks.TaskNotFound, core.AmbiguousTask):
                return None

        def thread_lines() -> list[conversation.Line]:
            talk = task_conversation()
            if talk is None:
                thread["lines"] = []
                return []
            notes = talk.comments
            # Every comment starts expanded; folds last for the session.
            thread["folded"] = {i for i in thread["folded"] if i < len(notes)}
            thread["count"] = len(notes)
            width = max(shutil.get_terminal_size((80, 24)).columns - 4, 40)
            head = dataclasses.replace(
                talk,
                heading=title_area.text,
                attribution="",
                description=body_area.text.splitlines(),
                comments=[],
                notes=[],
            )
            lines = conversation.render(head, set(), width)
            if descendant_subtasks:
                lines.append(conversation.Line("Subtasks", "bold"))
                lines += [
                    conversation.Line(
                        f"  {sub.task.state:<8}{sub.task.ref} {sub.task.text}"
                    )
                    for sub in descendant_subtasks
                    if sub.task is not None
                ]
                lines.append(conversation.Line(""))
            lines.append(conversation.Line(
                f"▾ Comments ({len(notes)})   + expand all · - collapse all", "bold"
            ))
            lines.append(conversation.Line(""))
            lines += conversation.thread(talk, thread["folded"], width)
            thread["lines"] = lines
            return lines

        def page_rows() -> int:
            info = comments_control.render_info if comments_control is not None else None
            return info.window_height if info is not None else 10

        def scroll_to(top: int) -> None:
            last = max(len(thread["lines"]) - page_rows(), 0)
            thread["top"] = max(0, min(top, last))

        def current_comment() -> int | None:
            """An explicit selection takes precedence while its header is visible."""
            lines = thread["lines"]
            top = thread["top"]
            visible = lines[top:top + page_rows()]
            for line in visible:
                if line.header and line.comment == thread["selected"]:
                    return line.comment
            if top < len(lines) and lines[top].comment is not None:
                return lines[top].comment
            for line in visible:
                if line.header:
                    return line.comment
            return None

        def show_comment(target: int) -> None:
            for index, line in enumerate(thread_lines()):
                if line.header and line.comment == target:
                    thread["selected"] = target
                    scroll_to(index)
                    return

        def comments_render():
            talk = task_conversation()
            notes = talk.comments if talk is not None else []
            label_text = f"Comments ({len(notes)})"
            focused = (
                workspace is not None and workspace.focused_index == comments_focus_index
            )
            style = "class:choice.focused" if focused else "class:field.label"
            if not comments_open():
                fragments = [("[SetCursorPosition]", ""), (style, f"[ ▸ {label_text} ]")]
                if notes:
                    authors = conversation.folded_summary(notes).split(": ", 1)[-1]
                    fragments.append(("class:dim", f"  {authors}"))
                return FormattedText(fragments)
            lines = thread_lines()
            scroll_to(thread["top"])
            current = current_comment()
            fragments = []
            for index, line in enumerate(lines):
                if index:
                    fragments.append(("", "\n"))
                if index == thread["top"]:
                    # The window scrolls to keep this visible, at the top.
                    fragments.append(("[SetCursorPosition]", ""))
                if line.header and line.comment == current:
                    fragments.append(("class:selected.other", f"▶ {line.text}"))
                else:
                    line_style = "class:dim" if line.style == "dim" else line.style
                    fragments.append((line_style, f"  {line.text}"))
            return FormattedText(fragments)

        def comments_height():
            if not comments_open():
                return 1
            return Dimension(min=3, preferred=max(len(thread_lines()), 1))

        def thread_comment() -> int | None:
            return current_comment()

        def focus_thread_comment(target: int) -> None:
            show_comment(target)

        def add_thread_comment(session: menu.InlineMenuSession, body: str) -> None:
            author = default_reporter()
            if not author:
                session.set_transient_message("No author name; set [user] name in ortask.ini")
                return
            try:
                lines = comments.add_comment(self.buf.read(), task_ref(), body, author)
            except (ValueError, tasks.TaskNotFound, core.AmbiguousTask) as exc:
                session.set_transient_message(f"Cannot add comment: {exc}")
                return
            self.buf.apply(lines, description=f"Comment on {task_ref()}")
            session.pop_view()
            thread_lines()
            focus_thread_comment(thread["count"] - 1)
            session.set_message("Added comment (unsaved) · Ctrl-S save · C-/ undo")

        def edit_thread_comment(session: menu.InlineMenuSession) -> None:
            if is_dirty():
                session.push_view(editor_warning_view())
                return
            target = thread_comment()

            def line_of(_metadata: tasks.TaskMetadata) -> int:
                notes = comments.task_comments(self.buf.read(), task_ref())
                if target is not None and target < len(notes):
                    return notes[target].line_num
                return _metadata.heading_line

            launch_editor_at(session, line_of)

        comments_control: Window | None = None
        thread_keys = KeyBindings()

        def thread_key(*keys: str):
            def register(handler):
                for key in keys:
                    thread_keys.add(key, filter=Condition(comments_open), eager=True)(handler)
                return handler
            return register

        @thread_key("q")
        def _thread_close(_event) -> None:
            workspace.editing_index = None
            self.session.set_message(None)

        def scroll_document(top: int) -> None:
            thread["selected"] = None
            scroll_to(top)

        @thread_key("up", "k")
        def _thread_up(_event) -> None:
            scroll_document(thread["top"] - 1)

        @thread_key("down", "j")
        def _thread_down(_event) -> None:
            scroll_document(thread["top"] + 1)

        @thread_key(" ", "pagedown")
        def _thread_page_down(_event) -> None:
            scroll_document(thread["top"] + max(page_rows() - 1, 1))

        @thread_key("pageup")
        def _thread_page_up(_event) -> None:
            scroll_document(thread["top"] - max(page_rows() - 1, 1))

        @thread_key("home")
        def _thread_home(_event) -> None:
            scroll_document(0)

        @thread_key("end")
        def _thread_end(_event) -> None:
            scroll_document(len(thread["lines"]))

        @thread_key("n", "p")
        def _thread_jump(event) -> None:
            forward = event.key_sequence[0].key == "n"
            top = thread["top"]
            selected = thread["selected"]
            if selected is not None and selected == current_comment():
                target = selected + (1 if forward else -1)
                if 0 <= target < thread["count"]:
                    show_comment(target)
                return
            lines = thread["lines"]
            indices = range(top + 1, len(lines)) if forward else range(top - 1, -1, -1)
            for index in indices:
                if lines[index].header:
                    show_comment(lines[index].comment)
                    return

        @thread_key("c-i", "enter")
        def _thread_fold(_event) -> None:
            target = current_comment()
            if target is not None:
                thread["folded"] ^= {target}
                show_comment(target)

        @thread_key("+", "-")
        def _thread_fold_all(event) -> None:
            target = current_comment()
            unfold = event.key_sequence[0].key == "+"
            thread["folded"] = set() if unfold else set(range(thread["count"]))
            if target is not None:
                show_comment(target)
            else:
                thread_lines()
                scroll_to(thread["top"])

        @thread_key("a")
        def _thread_add(_event) -> None:
            assert self.session is not None
            self.session.push_view(menu.MultilineInputView(
                text="",
                on_accept=add_thread_comment,
                title=f"Comment on {task_ref()}",
                accept_help="Add the comment",
                cancel_help="Cancel without adding a comment",
            ))

        @thread_key("e")
        def _thread_edit(_event) -> None:
            assert self.session is not None
            edit_thread_comment(self.session)

        comments_control = Window(
            FormattedTextControl(
                comments_render,
                focusable=True,
                show_cursor=False,
                key_bindings=thread_keys,
            ),
            height=comments_height,
            wrap_lines=False,
            get_vertical_scroll=lambda _window: thread["top"],
            always_hide_cursor=True,
        )
        compact_controls = VSplit(
            [
                state_control,
                Window(width=1),
                priority_control,
                Window(width=1),
                dependencies_control,
                Window(width=1),
                properties_control,
            ],
            height=1,
        )

        container = HSplit(
            [
                compact_controls,
                ConditionalContainer(
                    HSplit([
                        label("Title"),
                        title_area,
                        label("Body"),
                        body_area,
                        ConditionalContainer(
                            HSplit([label("Subtasks"), subtask_control]),
                            filter=Condition(lambda: bool(current_subtasks())),
                        ),
                    ]),
                    filter=~Condition(comments_open),
                ),
                comments_control,
            ]
        )

        def apply_workspace_edits() -> menu.ExitActionResult:
            nonlocal pending_completion
            pending_completion = None
            source = self.buf.read()
            changed_fields: list[str] = []
            try:
                target_state = draft["state"]
                assert target_state is not None
                check = dependencies.completion_check(source, task_ref(), target_state)
                removal = completion_removal(check)
                if removal is None:
                    pending_completion = check
                    return menu.ExitActionResult(False, " · ".join(check.lines()))
                new_lines = tasks.change_text(source, task_ref(), title_area.text)
                if new_lines is not None:
                    source = core.lines_to_text(new_lines)
                    changed_fields.append("title")
                body_target = (
                    conversation.body_prose(body_area.text, body_frame)
                    if body_frame is not None else body_area.text
                )
                new_lines = tasks.change_body(source, task_ref(), body_target)
                if new_lines is not None:
                    source = core.lines_to_text(new_lines)
                    changed_fields.append("body")
                if removal:
                    source = dependencies.remove_completion_blockers(
                        source, task_ref(), removal,
                    )
                    changed_fields.append("dependencies")
                new_lines = tasks.change_state(
                    source,
                    task_ref(),
                    target_state,
                )
                if new_lines is not None:
                    source = core.lines_to_text(new_lines)
                    changed_fields.append("state")
                new_lines = tasks.change_priority(
                    source,
                    task_ref(),
                    draft["priority"],
                )
                if new_lines is not None:
                    source = core.lines_to_text(new_lines)
                    changed_fields.append("priority")
            except tasks.TaskNotFound:
                return menu.ExitActionResult(
                    False,
                    f"task {task_ref()} no longer exists",
                )
            except ValueError as exc:
                return menu.ExitActionResult(False, str(exc))

            if changed_fields:
                fields = " and ".join(changed_fields)
                self.buf.apply(
                    source.splitlines(),
                    description=f"Edit {task_ref()} {fields}",
                )
            return menu.ExitActionResult(True)

        def mark_workspace_saved() -> None:
            nonlocal completion_choice
            baseline["title"] = title_area.text
            baseline["body"] = body_area.text
            baseline["state"] = draft["state"]
            baseline["priority"] = draft["priority"]
            completion_choice = None
            reset_workspace_undo()

        def save_completion_view(
            check: dependencies.CompletionCheck,
            on_saved: Callable[[menu.InlineMenuSession], None] | None,
        ) -> menu.MenuView:
            def choose(session: menu.InlineMenuSession, option: _CompletionOption) -> None:
                nonlocal completion_choice
                session.pop_view()
                if option.action == "open":
                    self._open_completion_link(session, option.link)
                    return
                if option.action == "cancel":
                    session.set_message("Completion changed · review State before saving")
                    return
                completion_choice = (check, option.remove)
                if save_workspace(session, on_saved) and on_saved is not None:
                    on_saved(session)

            return self._completion_view(check, choose)

        def save_workspace(
            session: menu.InlineMenuSession,
            on_saved: Callable[[menu.InlineMenuSession], None] | None = None,
        ) -> bool:
            prepared = apply_workspace_edits()
            if not prepared.success:
                if pending_completion is not None:
                    session.push_view(save_completion_view(pending_completion, on_saved))
                else:
                    session.set_transient_message(prepared.message)
                return False
            changed = self.buf.dirty
            try:
                self.buf.save()
            except BufferChangedError as exc:
                session.set_transient_message(str(exc))
                return False
            message = saved_message(self.buf, changed)
            mark_workspace_saved()
            session.set_outcome(message)
            return True

        def launch_editor_at(
            session: menu.InlineMenuSession,
            find_line: Callable[[tasks.TaskMetadata], int],
            on_done: Callable[[], None] | None = None,
        ) -> None:
            # Saving first can move the target, so look it up at the last moment.
            try:
                line = find_line(tasks.task_metadata(self.buf.read(), task_ref()))
            except tasks.TaskNotFound:
                session.set_transient_message(f"task {task_ref()} no longer exists")
                return
            self._suspend_for_editor(
                session,
                line,
                on_done or (lambda: session.replace_view(self._focus_view(item))),
            )

        def launch_editor(session: menu.InlineMenuSession) -> None:
            launch_editor_at(session, lambda found: found.heading_line)

        def dirty_resolution_view(
            *,
            summary: str,
            save_detail: str,
            discard_detail: str,
            on_saved: Callable[[menu.InlineMenuSession], None],
            on_discarded: Callable[[menu.InlineMenuSession], None],
        ) -> menu.MenuView:
            rows = [
                menu.MenuRow(1, "SAVE", save_detail),
                menu.MenuRow(2, "CONTINUE", "Return to the task workspace"),
                menu.MenuRow(3, "DISCARD", discard_detail),
            ]

            def handle_resolution(
                session: menu.InlineMenuSession,
                result: menu.MenuResult,
            ) -> None:
                if result.action != "select" or result.index is None:
                    return
                if result.index == 1:
                    session.pop_view()
                    return
                if result.index == 2:
                    discard_workspace_edits()
                    session.pop_view()
                    on_discarded(session)
                    return

                session.pop_view()
                if save_workspace(session, on_saved):
                    on_saved(session)

            return menu.MenuView(
                rows=rows,
                on_result=handle_resolution,
                title=f"Unsaved task edits: {task_ref()}",
                title_right=self._file_context(),
                summary=summary,
                instruction=(
                    "↑↓/jk · ↵ choose · Esc/b/q continue editing"
                ),
                select_help="Choose how to handle unsaved task edits",
                back_help="Continue editing without resolving changes",
                selected_index=1,
            )

        def exit_warning_view() -> menu.MenuView:
            def finish_saved_exit(session: menu.InlineMenuSession) -> None:
                session.pop_view(message=saved_message(self.buf))

            def finish_discarded_exit(session: menu.InlineMenuSession) -> None:
                session.pop_view(
                    message=f"Discarded unsaved edits to {task_ref()}"
                )

            return dirty_resolution_view(
                summary=(
                    "One or more task fields differ from the workspace baseline"
                ),
                save_detail=(
                    f"Save all changes to {self.buf.path.name} and return"
                ),
                discard_detail="Discard unsaved task-field edits and return",
                on_saved=finish_saved_exit,
                on_discarded=finish_discarded_exit,
            )

        def back(session: menu.InlineMenuSession) -> bool:
            if not is_dirty():
                return True
            session.push_view(exit_warning_view())
            return False

        def editor_warning_view(
            launch: Callable[[menu.InlineMenuSession], None] = launch_editor,
        ) -> menu.MenuView:
            return dirty_resolution_view(
                summary="Resolve workspace edits before opening the editor",
                save_detail=(
                    f"Save all changes to {self.buf.path.name} and open editor"
                ),
                discard_detail="Discard workspace edits and open editor",
                on_saved=launch,
                on_discarded=launch,
            )

        def open_metadata_in_editor(
            session: menu.InlineMenuSession,
            find_line: Callable[[tasks.TaskMetadata], int],
            *,
            pop_current: bool = True,
            on_done: Callable[[], None] | None = None,
        ) -> None:
            """Optionally leave a child view, then hand off as the editor button does."""

            def launch(inner: menu.InlineMenuSession) -> None:
                launch_editor_at(inner, find_line, on_done)

            if pop_current:
                session.pop_view()
            if is_dirty():
                session.push_view(editor_warning_view(launch))
            else:
                launch(session)

        def property_problem_view(
            found: tasks.TaskMetadata,
            on_done: Callable[[], None] | None = None,
        ) -> menu.MenuView:
            assert found.problem_line is not None

            def handle(
                session: menu.InlineMenuSession,
                result: menu.MenuResult,
            ) -> None:
                if result.action == "edit":
                    open_metadata_in_editor(
                        session, lambda current: current.properties_line, on_done=on_done
                    )
                    return
                if result.action != "select" or result.index is None:
                    return
                if result.index == 0:
                    open_metadata_in_editor(
                        session, lambda current: current.properties_line, on_done=on_done
                    )
                else:
                    session.pop_view()

            return menu.MenuView(
                rows=[
                    menu.MenuRow(
                        1,
                        "CONTINUE",
                        f"Open the external editor at line {found.problem_line + 1}",
                    ),
                    menu.MenuRow(2, "BACK", "Return to the task workspace"),
                ],
                on_result=handle,
                title=f"Property drawer problem: {task_ref()}",
                title_right=self._file_context(),
                summary=f"{found.errors[0]}. Continue?",
                instruction="↑↓/jk · ↵/e choose · C-g help · Esc/b/q back",
                actions={"e": _EDIT_MENU_ACTION},
                select_help="Choose whether to open the external editor",
                status_text=self._buffer_status,
            )

        def properties_view(
            key: str | None,
            on_done: Callable[[], None] | None,
        ) -> menu.MenuView:
            def locate(text: str) -> orglib.OutlineEntry:
                found = tasks.task_metadata(text, task_ref())
                return next(entry for entry in orglib.parse(text).outline()
                            if entry.heading_span.start_line == found.heading_line)

            original = self.buf.read()
            found_meta = tasks.task_metadata(original, task_ref())
            entry = locate(original)
            values = property_values(entry)
            signature = original[entry.drawer_span.start:entry.drawer_span.end] if entry.drawer_span else ""

            def sync_signature(text: str) -> tuple[keyvalueui.Field, ...]:
                nonlocal signature, metadata
                latest = locate(text)
                signature = text[latest.drawer_span.start:latest.drawer_span.end] if latest.drawer_span else ""
                metadata = tasks.task_metadata(text, task_ref())
                if workspace is not None:
                    workspace.summary = summary(len(descendant_subtasks))
                    workspace.header_detail = attribution()
                return tuple(
                    keyvalueui.Field(v.key, v.value, v.source)
                    for v in property_values(latest)
                )

            def apply(fields: tuple[keyvalueui.Field, ...]) -> None:
                try:
                    current = self.buf.read()
                    latest = locate(current)
                except tasks.TaskNotFound as exc:
                    raise ValueError(f"task {task_ref()} no longer exists") from exc
                current_signature = current[latest.drawer_span.start:latest.drawer_span.end] if latest.drawer_span else ""
                if current_signature != signature:
                    raise ValueError("Properties changed while Properties was open; reopen Properties")
                revised = replace_properties(current, latest, tuple(
                    PropertyValue(f.key, f.value, f.source) for f in fields
                ))
                if revised == current:
                    return
                self.buf.apply_text(revised, description=f"Edit {task_ref()} properties")
                sync_signature(revised)

            def external(session: menu.InlineMenuSession, index: int | None) -> None:
                def target(found: tasks.TaskMetadata) -> int:
                    if found.drawer_line is not None and index is not None:
                        return found.drawer_line + 1 + index
                    return found.properties_line
                open_metadata_in_editor(session, target, on_done=on_done)

            def step_history(
                session: menu.InlineMenuSession, *, is_undo: bool
            ) -> tuple[keyvalueui.Field, ...] | None:
                description = self.buf.undo() if is_undo else self.buf.redo()
                verb = "undo" if is_undo else "redo"
                if description is None:
                    session.set_transient_message(f"Nothing to {verb}")
                    return None
                try:
                    refreshed = sync_signature(self.buf.read())
                except (tasks.TaskNotFound, ValueError) as exc:
                    session.pop_view(message=str(exc))
                    return None
                past = "Undid" if is_undo else "Redid"
                session.set_transient_message(f"{past}: {description}")
                return refreshed

            editor = keyvalueui.KeyValueEditor(
                tuple(keyvalueui.Field(v.key, v.value, v.source) for v in values),
                title=f"Properties: {task_ref()}",
                validate=validate_property,
                apply=apply,
                external=external,
                save=lambda session: None if save_workspace(session) else None,
                undo=lambda session: step_history(session, is_undo=True),
                redo=lambda session: step_history(session, is_undo=False),
                noun=("property", "properties"),
                extra_summary=found_meta.planning,
                empty_text="(no properties — press a to add or e for editor)",
                owner=self,
            )
            editor.view.title_right = self._file_context()
            editor.view.status_text = self._buffer_status
            if key is not None:
                editor.view.selected_index = next(
                    (index for index, value in enumerate(values) if value.key.upper() == key),
                    0,
                )
            return editor.view

        def change_choice(
            session: menu.InlineMenuSession,
            focus_index: int,
            direction: int,
        ) -> None:
            nonlocal completion_choice
            if focus_index != 0:
                draft["priority"] = tasks.shift_priority(draft["priority"], direction)
                session.set_message(None)
                return

            current = draft["state"]
            assert current is not None
            canonical = "MOOT" if current == "SUPERSEDED" else current
            index = WORKSPACE_STATE_OPTIONS.index(canonical)
            target = WORKSPACE_STATE_OPTIONS[(index + direction) % len(WORKSPACE_STATE_OPTIONS)]
            try:
                check = dependencies.completion_check(self.buf.read(), task_ref(), target)
            except (ValueError, core.AmbiguousTask) as exc:
                session.set_transient_message(str(exc))
                return

            if not check.needs_decision:
                draft["state"] = target
                completion_choice = None
                session.set_message(check.lines()[-1] if check.open_subtasks else None)
                return

            def choose(inner: menu.InlineMenuSession, option: _CompletionOption) -> None:
                nonlocal completion_choice
                inner.pop_view()
                if option.action == "open":
                    self._open_completion_link(inner, option.link)
                elif option.action in {"keep", "remove"}:
                    draft["state"] = target
                    completion_choice = (check, option.remove)
                    inner.set_message(f"State drafted as {target} · Ctrl-S save")

            session.push_view(self._completion_view(check, choose))

        def move_subtask_list(
            session: menu.InlineMenuSession,
            focus_index: int,
            direction: int,
        ) -> None:
            if focus_index != subtask_focus_index:
                return
            subtasks = current_subtasks()
            selected = selected_subtask_index(subtasks)
            set_selected_subtask(subtasks, selected + direction)
            session.set_message(None)

        def open_properties(
            session: menu.InlineMenuSession,
            key: str | None = None,
            on_done: Callable[[], None] | None = None,
        ) -> None:
            try:
                current = tasks.task_metadata(self.buf.read(), task_ref())
            except tasks.TaskNotFound:
                session.set_transient_message(
                    f"task {task_ref()} no longer exists"
                )
                return
            if current.errors:
                session.push_view(property_problem_view(current, on_done))
                return
            session.push_view(properties_view(key, on_done))

        def roadmap_view() -> menu.MenuView:
            report: dependencies.Roadmap
            source: str

            def refresh(_session: menu.InlineMenuSession | None = None) -> None:
                nonlocal report, source
                source = self.buf.read()
                ref = task_ref()
                try:
                    report = dependencies.trace_roadmap(source, (ref,))
                except (ValueError, core.AmbiguousTask) as exc:
                    view.rows = []
                    view.summary = str(exc)
                    view.preamble = ""
                    return
                view.title = f"Roadmap: {ref}"
                view.summary = report.summary
                view.preamble = "\n".join(f"Warning: {warning}" for warning in report.warnings)
                view.rows = [
                    menu.MenuRow(i, step.state or "?", step.description())
                    for i, step in enumerate(report.steps, start=1)
                ]
                view.clamp_selection()

            def handle(session: menu.InlineMenuSession, result: menu.MenuResult) -> None:
                if result.action != "select" or result.index is None:
                    return
                if source != self.buf.read():
                    refresh(session)
                    session.set_transient_message("Roadmap changed; select the step again")
                    return
                step = report.steps[result.index]
                item = next(
                    (item for item in load_menu_items(self.buf)
                     if item.task is not None and item.task.ref == step.ref
                     and item.line_num is not None and item.line_num + 1 == step.line),
                    None,
                )
                if item is None:
                    session.set_transient_message("This step has no task workspace")
                else:
                    session.push_view(self._focus_view(item))

            view = menu.MenuView(
                rows=[],
                on_result=handle,
                title=f"Roadmap: {task_ref()}",
                title_right=self._file_context(),
                instruction="↑↓/jk · Enter open task · Esc back",
                empty_text="(no roadmap steps)",
                select_help="Open the highlighted roadmap step",
                back_help="Return to Dependencies",
                status_text=self._buffer_status,
                on_resume=refresh,
            )
            refresh()
            return view

        def dependency_view() -> menu.MenuView:
            rows: list[_DependencyRow] = []
            prefix = self.buf.project or self.buf.path.parent.name
            source = self.buf.read()

            def refresh(_session: menu.InlineMenuSession | None = None) -> None:
                nonlocal source
                refresh_subtasks(_session)
                source = self.buf.read()
                details = current_dependencies()
                rows[:] = _dependency_rows(details) if details is not None else []
                view.summary = f"Dependencies: {dependency_status()}"
                view.rows = [
                    menu.MenuRow(index, row.status, row.text)
                    for index, row in enumerate(rows, start=1)
                ]
                if task_exists:
                    view.rows.append(menu.MenuRow(len(rows) + 1, "", "+ Add a prerequisite…"))
                view.clamp_selection()

            def edit_link(
                session: menu.InlineMenuSession,
                other_ref: _TrackedRef,
                *,
                add_dependent: bool,
            ) -> None:
                origin, other = task_ref(), other_ref()
                dependent, prerequisite = (other, origin) if add_dependent else (origin, other)
                editor = dependencies.BlockerEditor(self.buf.read(), prefix)
                try:
                    revised = editor.edit(dependent, prerequisite)
                except ValueError as exc:
                    session.set_transient_message(str(exc))
                    return
                if add_dependent:
                    description = f"Added {dependent} as a dependent of {prerequisite}"
                else:
                    description = f"Added {prerequisite} as a prerequisite for {dependent}"
                self.buf.apply_text(revised, description=description)
                session.pop_view()
                selected_ref = other_ref()
                view.selected_index = next(
                    (index for index, row in enumerate(rows)
                     if row.link is not None and row.link.task_id == selected_ref
                     and row.prerequisite != add_dependent),
                    view.selected_index,
                )
                session.set_message(f"{description} · Ctrl-S save · C-/ undo")

            def remove_link(session: menu.InlineMenuSession, row: _DependencyRow) -> None:
                if row.link is None:
                    session.set_transient_message("Select a prerequisite or dependent to remove")
                    return
                if self.buf.read() != source:
                    refresh(session)
                    session.set_transient_message("Dependencies changed; select the link again")
                    return
                origin = task_ref()
                editor = dependencies.BlockerEditor(source, prefix)
                try:
                    revised = editor.remove_link(
                        origin, row.link.line_num, prerequisite=row.prerequisite,
                    )
                except ValueError as exc:
                    session.set_transient_message(str(exc))
                    return
                other = row.link.task_id or core.line_ref(row.link.line_num)
                dependent, prerequisite = (origin, other) if row.prerequisite else (other, origin)
                description = f"Removed {prerequisite} as a prerequisite for {dependent}"
                self.buf.apply_text(revised, description=description)
                refresh(session)
                session.set_message(f"{description} · Ctrl-S save · C-/ undo")

            def open_picker(session: menu.InlineMenuSession, *, add_dependent: bool) -> None:
                editor = dependencies.BlockerEditor(self.buf.read(), prefix)
                ref = task_ref()
                try:
                    candidates = editor.candidates(ref, add_dependent=add_dependent)
                except ValueError as exc:
                    session.set_transient_message(str(exc))
                    return
                options = [(task, _TrackedRef(self.buf, task.ref)) for task in candidates]

                def filter_rows(query: str) -> list[menu.MenuRow]:
                    terms = query.casefold().split()
                    matches = []
                    for index, (task, _) in enumerate(options, start=1):
                        heading = f"{core.display_id(task)} {task.text}"
                        if all(term in heading.casefold() for term in terms):
                            matches.append(menu.MenuRow(index, task.state, heading))
                    return matches

                def select(session: menu.InlineMenuSession, result: menu.MenuResult) -> None:
                    if result.action == "select" and result.index is not None:
                        number = picker.rows[result.index].number
                        edit_link(session, options[number - 1][1], add_dependent=add_dependent)

                origin = editor.tasks[ref]
                heading = f"{core.display_id(origin)} {origin.text}"
                title = (
                    f"Add a task that depends on {heading}" if add_dependent
                    else f"Add a prerequisite for {heading}"
                )
                picker = menu.MenuView(
                    rows=filter_rows(""),
                    on_result=select,
                    title=title,
                    instruction="Enter add · ↑↓ select · Esc cancel",
                    empty_text="(no eligible tasks match)",
                    select_help="Stage the selected dependency",
                    back_help="Cancel adding a dependency",
                    filter_rows=filter_rows,
                    filter_prompt="Filter by task ID or title: ",
                )
                session.push_view(picker)

            def handle(session: menu.InlineMenuSession, result: menu.MenuResult) -> None:
                if result.action in {"undo", "redo"}:
                    step = self.buf.undo if result.action == "undo" else self.buf.redo
                    description = step()
                    refresh(session)
                    verb = "Undid" if result.action == "undo" else "Redid"
                    message = f"{verb}: {description}" if description else f"Nothing to {result.action}"
                    session.set_message(message)
                    return
                if result.action == "save":
                    self._save_buffer(session)
                    return
                if result.action == "roadmap":
                    session.push_view(roadmap_view())
                    return
                if result.action in {"add_prerequisite", "add_dependent"}:
                    open_picker(session, add_dependent=result.action == "add_dependent")
                    return
                if result.index is None:
                    return
                if result.index == len(rows):
                    if result.action == "select":
                        open_picker(session, add_dependent=False)
                    return

                row = rows[result.index]
                if result.action == "remove":
                    remove_link(session, row)
                    return
                if result.action != "select":
                    return
                if row.opens_properties:
                    open_properties(session, "BLOCKER", refresh)
                    return
                target = _dependency_target(self.buf, row)
                if target is not None:
                    session.push_view(self._focus_view(target))
                elif row.link is not None:
                    session.set_transient_message("This heading has no task workspace")

            view = menu.MenuView(
                rows=[],
                on_result=handle,
                title=f"Dependencies: {task_ref()}",
                title_right=self._file_context(),
                instruction="Enter open · a prerequisite · b dependent · d remove · r roadmap · Esc back",
                empty_text="(task no longer available)",
                actions={
                    "a": menu.MenuAction("add_prerequisite", "a", "Add a prerequisite"),
                    "b": menu.MenuAction("add_dependent", "b", "Add a dependent"),
                    "d": menu.MenuAction("remove", "d", "Remove the selected dependency"),
                    "r": menu.MenuAction("roadmap", "r", "Show a work order for this task"),
                    "c-s": _SAVE_MENU_ACTION,
                    "c-_": _UNDO_MENU_ACTION,
                    "c-r": _REDO_MENU_ACTION,
                },
                select_help="Open the related task, blocker properties, or task picker",
                back_help="Return to the originating task workspace",
                on_resume=refresh,
                status_text=self._buffer_status,
            )
            refresh()
            return view

        def workspace_external(session: menu.InlineMenuSession) -> None:
            if workspace is not None and workspace.focused_index == properties_focus_index:
                try:
                    current = tasks.task_metadata(self.buf.read(), task_ref())
                except tasks.TaskNotFound:
                    session.set_transient_message(
                        f"task {task_ref()} no longer exists"
                    )
                    return
                if current.errors:
                    session.push_view(property_problem_view(current))
                    return
                open_metadata_in_editor(
                    session,
                    lambda latest: latest.properties_line,
                    pop_current=False,
                )
                return
            if is_dirty():
                session.push_view(editor_warning_view())
            else:
                launch_editor(session)

        def activate_control(
            session: menu.InlineMenuSession,
            focus_index: int,
        ) -> None:
            if focus_index == dependencies_focus_index:
                session.push_view(dependency_view())
                return
            if focus_index == properties_focus_index:
                open_properties(session)
                return
            if focus_index == subtask_focus_index:
                subtasks = current_subtasks()
                if not subtasks:
                    session.set_transient_message(
                        f"{task_ref()} has no subtasks to open"
                    )
                    return
                selected = selected_subtask_index(subtasks)
                session.push_view(self._focus_view(subtasks[selected]))
                return

        tags = item.task.tags or "none"
        subtask_count = len(descendant_subtasks)

        def attribution() -> str:
            try:
                return conversation.attribution(self.buf.read(), task_ref())
            except (tasks.TaskNotFound, core.AmbiguousTask):
                return ""

        def summary(count: int) -> str:
            parts = [f"Tags: {tags}"]
            if metadata.planning is not None:
                parts.append(metadata.planning)
            parts.extend([
                f"Subtasks: {count}",
                f"Line: {item.task.line_num + 1}",
            ])
            return " · ".join(parts)

        def refresh_subtasks(_session: menu.InlineMenuSession | None) -> None:
            nonlocal descendant_subtasks, metadata, task_exists
            try:
                metadata = tasks.task_metadata(self.buf.read(), task_ref())
            except tasks.TaskNotFound:
                task_exists = False
                return
            task_exists = True
            descendant_subtasks = _descendant_subtasks(
                self.buf,
                _refresh_item(self.buf, item),
            )
            selected_subtask_index(descendant_subtasks)
            if workspace is not None:
                workspace.summary = summary(len(descendant_subtasks))
                workspace.header_detail = attribution()

        focus_targets = [
            state_control,
            priority_control,
            dependencies_control,
            properties_control,
            title_area,
            body_area,
        ]
        if subtask_focus_index is not None:
            focus_targets.append(subtask_control)
        focus_targets.append(comments_control)
        activate_focus_indices = {dependencies_focus_index, properties_focus_index}
        edit_focus_indices = {
            0, 1, title_focus_index, body_focus_index, comments_focus_index,
        }
        if subtask_focus_index is not None:
            activate_focus_indices.add(subtask_focus_index)
            edit_focus_indices.add(subtask_focus_index)
        workspace = menu.WorkspaceView(
            container=container,
            focus_targets=focus_targets,
            on_save=save_workspace,
            title=f"Edit {task_ref()}",
            title_right=self._file_context(),
            summary=summary(subtask_count),
            header_detail=attribution(),
            instruction=(
                "↑↓←→ fields · Enter edit/open · e editor · "
                "Ctrl-S save · C-g help · Esc back"
            ),
            editing_instruction=lambda: (
                "↑↓ PgDn · n/p · Tab fold · +/- all · "
                "a add · e edit · q/Esc close"
                if comments_open() else
                "EDITING FIELD · arrows edit · Esc finish · Ctrl-S save · C-g help"
            ),
            help_entries=[
                ("Arrow keys", "Move among fields and actions"),
                ("Tab/Shift-Tab", "Move among fields and actions"),
                ("Enter (field)", "Begin editing the focused field"),
                ("Typing (editing)", "Edit the title or body"),
                ("Left/Right (editing)", "Change state or priority"),
                ("Enter (title/choice)", "Finish editing the field"),
                ("Enter (body)", "Insert a newline"),
                ("Up/Down (subtasks)", "Move after entering the subtask list"),
                ("Page Up/Down", "Move five subtasks at a time"),
                ("Enter (subtask)", "Open the highlighted child workspace"),
                ("Enter (Deps)", "Show prerequisites, dependents, and evaluation problems"),
                ("Enter (Properties)", "Open the task's properties list"),
                ("e (navigation)", "Open this task (or focused Properties) in the external editor"),
                ("Enter (Comments)", "Open the document; q or Esc closes it"),
                ("↑↓ Space n/p (comments)", "Scroll; jump to the next or previous comment"),
                ("Enter/Tab (comments)", "Fold or unfold the comment at the cursor"),
                ("+/- (comments)", "Unfold or fold every comment"),
                ("a / e (comments)", "Add a comment; open the editor at this one"),
                ("Ctrl-S", f"Save the entire {self.buf.path.name} file"),
                ("Esc", "Finish editing; from navigation, return"),
                ("C-g", "Show or close this help"),
            ],
            edit_focus_indices=frozenset(edit_focus_indices),
            multiline_edit_focus_indices=frozenset({body_focus_index}),
            focused_index=title_focus_index,
            is_dirty=is_dirty,
            on_back=back,
            on_resume=refresh_subtasks,
            status_text=self._buffer_status,
            choice_focus_indices=frozenset({0, 1}),
            on_choice_change=change_choice,
            list_focus_indices=(
                frozenset({subtask_focus_index})
                if subtask_focus_index is not None
                else frozenset()
            ),
            on_list_move=move_subtask_list,
            activate_focus_indices=frozenset(activate_focus_indices),
            on_activate=activate_control,
            # Rows the open document needs beyond what the hidden fields used.
            extra_height=lambda: (
                max(len(thread_lines()) - WORKSPACE_FIELD_ROWS, 0)
                if comments_open() else 0
            ),
            on_external=workspace_external,
            exit_owner=self,
            exit_label=task_ref(),
            prepare_exit=apply_workspace_edits,
            mark_exit_saved=mark_workspace_saved,
            discard_exit=discard_workspace_edits,
        )

        def clear_saved_message(_buffer) -> None:
            if self.session is not None and is_dirty():
                self.session.set_message(None)

        title_area.buffer.on_text_changed += clear_saved_message
        body_area.buffer.on_text_changed += clear_saved_message
        return workspace

    def _priority_view(self, item: MenuItem) -> menu.MenuView:
        assert item.task is not None
        current = item.task.priority
        rows = [
            menu.MenuRow(index, priority or "NONE", description)
            for index, (priority, description) in enumerate(
                PRIORITY_OPTIONS,
                start=1,
            )
        ]
        start_index = next(
            index
            for index, (priority, _) in enumerate(PRIORITY_OPTIONS)
            if priority == current
        )

        def handle(
            session: menu.InlineMenuSession,
            result: menu.MenuResult,
        ) -> None:
            if result.action != "select" or result.index is None:
                return
            _set_priority(self.buf, item, PRIORITY_OPTIONS[result.index][0])
            session.pop_view()

        return menu.MenuView(
            rows=rows,
            on_result=handle,
            title=f"Set priority for {item.task.ref}",
            title_right=self._file_context(),
            summary=f"Current priority: {current or 'none'}",
            instruction="↑↓/jk · ↵ set · C-g help · Esc/b/q cancel",
            select_help="Set the highlighted priority",
            selected_index=start_index,
            status_text=self._buffer_status,
        )

    def _suspend_for_editor(
        self,
        session: menu.InlineMenuSession,
        line_num: int | None,
        on_done: Callable[[], None],
    ) -> None:
        session.suspend(
            lambda: _open_editor(self.buf, line_num),
            on_done=on_done,
        )


def _interactive_task_menu(
    project: Project,
    buf: OrgBuffer,
    include_done: bool,
    *,
    filter_mode: str | None = None,
) -> None:
    InteractiveTaskController(
        project, buf, include_done, filter_mode=filter_mode
    ).run()


def _numbered_task_menu(
    project: Project,
    buf: OrgBuffer,
    include_done: bool,
    *,
    dashboard: bool = True,
    filter_mode: str | None = None,
) -> None:
    filter_mode = _task_filter_mode(include_done, filter_mode)
    while True:
        try:
            items = load_menu_items(buf, filter_mode=filter_mode)
        except ValueError as exc:
            print(exc)
            return
        by_line = dependencies.dependencies_by_line(buf.read())
        if dashboard:
            _print_dashboard(f"{project.name} tasks", buf.path, items, by_line)
        else:
            title = f"{project.name} tasks ({buf.path})"
            _print_items(title, items, by_line)
        try:
            choice = _prompt_choice(len(items), allow_editor=True, allow_filter=True)
        except menu.ContextCancelled:
            return
        if choice in {"b", "q"}:
            return
        if choice == "e":
            _open_editor(buf, None)
            continue
        if choice in {"\x14", "c-t"}:
            filter_mode = _next_task_filter(filter_mode)
            continue
        if not choice.isdigit() or not 1 <= int(choice) <= len(items):
            print("invalid choice")
            continue

        item = items[int(choice) - 1]
        focus_menu(buf, item)


def local_file_menu(
    org_file: Path,
    include_done: bool = True,
    *,
    filter_mode: str | None = None,
) -> int:
    project_path = org_file.parent.resolve()
    project = Project(
        name=project_path.name or str(project_path),
        path=project_path,
        org_file=org_file,
    )
    task_menu(project, include_done, dashboard=True, filter_mode=filter_mode)
    return 0


def _numbered_focus_menu(buf: OrgBuffer, item: MenuItem) -> None:
    task_ref = _TrackedRef(buf, item.task.ref) if item.task is not None else None

    def refresh() -> MenuItem | None:
        if task_ref is None:
            return item
        current = core.find_by_id(core.parse_org(buf.read()), task_ref())
        if current is None:
            print("The originating task no longer exists")
            return None
        return MenuItem(item.label, item.detail, current, current.line_num)

    _show_context(buf, item)
    while True:
        current = refresh()
        if current is None:
            return
        item = current
        subtasks = _direct_subtasks(buf, item)
        print()
        if subtasks:
            print("Subtasks:")
            for idx, subtask in enumerate(subtasks, start=1):
                print(f"  {idx}. {subtask.label}")
        print("Actions:")
        dependency_choice = str(len(subtasks) + 1)
        if item.task:
            print(f"  {dependency_choice}. open dependencies")
            print("  d. mark DONE")
            print(f"  p. set priority (current: {item.task.priority or 'none'})")
        if item.task:
            print("  c. read the task and its comments")
        print("  e. open in editor")
        if item.task:
            print("  m. open properties in editor")
        print("  Esc/b/q. back one level")
        try:
            choice = menu.prompt_text("number, c/d/p/e/m, Esc/b/q").lower()
        except menu.ContextCancelled:
            return
        if choice in {"b", "q"}:
            return
        if choice.isdigit() and 1 <= int(choice) <= len(subtasks):
            focus_menu(buf, subtasks[int(choice) - 1])
        elif choice == dependency_choice and item.task:
            _numbered_dependencies(buf, item)
        elif choice == "c" and item.task:
            talk = conversation.read(buf.read(), item.task.ref)
            width = max(shutil.get_terminal_size((80, 24)).columns - 2, 40)
            print()
            for line in conversation.render(talk, set(), width):
                print(line.text)
            continue
        elif choice == "d" and item.task:
            _mark_done(buf, item)
        elif choice == "p" and item.task:
            _priority_picker(buf, item)
        elif choice == "e":
            _open_editor(buf, item.line_num)
            continue
        elif choice == "m" and item.task:
            _numbered_open_properties(buf, item)
            continue
        else:
            print("invalid choice")
            continue
        current = refresh()
        if current is None:
            return
        _show_context(buf, current)


def _numbered_dependencies(buf: OrgBuffer, item: MenuItem) -> None:
    assert item.task is not None
    task_ref = _TrackedRef(buf, item.task.ref)
    while True:
        task = core.find_by_id(core.parse_org(buf.read()), task_ref())
        if task is None:
            return
        details = dependencies.dependencies_by_line(buf.read()).get(task.line_num)
        if details is None:
            print("Dependencies: unevaluated")
            return
        print(f"Dependencies: {details.status if details.has_details else 'none'}")
        rows = _dependency_rows(details)
        if not rows:
            print("  (no prerequisites or dependents)")
        for index, row in enumerate(rows, start=1):
            print(f"  {index}. {row.status} {row.text}")
        try:
            choice = menu.prompt_text("number, Esc/b/q").lower()
        except menu.ContextCancelled:
            return
        if choice in {"b", "q"}:
            return
        if not choice.isdigit() or not 1 <= int(choice) <= len(rows):
            print("invalid choice")
            continue
        row = rows[int(choice) - 1]
        target = _dependency_target(buf, row)
        if target is not None:
            _numbered_focus_menu(buf, target)
        elif row.opens_properties:
            _numbered_open_properties(buf, MenuItem(item.label, item.detail, task, task.line_num))
        elif row.link is not None:
            print("This heading has no task workspace")


def _numbered_open_properties(buf: OrgBuffer, item: MenuItem) -> None:
    assert item.task is not None
    metadata = tasks.task_metadata(buf.read(), item.task.ref)
    if metadata.errors:
        print(f"Property drawer problem: {metadata.errors[0]}")
        try:
            answer = menu.prompt_text(
                f"Continue to the editor at line {metadata.properties_line + 1}? [y/N]"
            )
        except menu.ContextCancelled:
            return
        if answer.lower() not in {"y", "yes"}:
            return
    _open_editor(buf, metadata.properties_line)


def focus_menu(buf: OrgBuffer, item: MenuItem) -> None:
    _numbered_focus_menu(buf, item)
