"""Task-file discovery, ID helpers, and atomic writes.

This module is shared by both the local task tool (``ortask.py`` via
``ortasklib.tasks``) and the project-layer tools (``projmgr.py``/``taskui``
via ``ortasklib.manager``). It contains no CLI parsing, no ``sys.exit`` calls,
and no command names — just reusable building blocks that operate on in-memory
strings and individual files.

Org syntax itself lives in the standalone ``orglib`` package; the names below
that come from :mod:`orglib.syntax` are re-exported here for callers that
predate the split.
"""

from __future__ import annotations

import difflib
import os
import shlex
import tempfile
from pathlib import Path

# Org syntax lives in the standalone ``orglib`` package. These names are
# re-exported so that ``core.parse_org``, ``core.TodoItem``, and the heading
# regexes keep resolving for the callers that already use them.
from orglib.syntax import (  # noqa: F401 — re-exported for existing callers
    BARE_HEADING_RE,
    BARE_WEEK_ID_RE,
    DIRECTORIES_HEADING_RE,
    HEADING_RE,
    LIST_BULLET_RE,
    NUMERIC_ID_RE,
    ORG_HEADING_RE,
    TASK_ID_PATTERN,
    TASK_STATE_PATTERN,
    TASK_STATES,
    TASKS_HEADING_RE,
    TEMPLATE_HEADING_RE,
    TERMINAL_STATES,
    TodoItem,
    TOPLEVEL_HEADING_RE,
    WEEK_ID_PARTS_RE,
    WEEK_ID_RE,
    LINE_SELECTOR_RE,
    TASK_ID_RE,
    canonical_id,
    count_template_sections,
    line_ref,
    find_tasks_range,
    find_template_range,
    parse_directories,
    parse_org,
)

PRIMARY_PROBE_NAMES = ["tasks.org", "task.org"]
COMPAT_PROBE_NAMES = ["todo.org"]
PRIVATE_ORG_SUFFIX = "-private.org"


class OrgFileDiscoveryError(Exception):
    """Raised when task-file discovery finds ambiguous candidates."""


# ---------------------------------------------------------------------------
# File discovery
# ---------------------------------------------------------------------------

def is_private_org_file(path: Path) -> bool:
    """Whether a filename is reserved from automatic task-file discovery."""
    return path.name.endswith(PRIVATE_ORG_SUFFIX)


def _relative_to_cwd(path: Path) -> Path:
    return Path(os.path.relpath(path, Path.cwd()))


def _format_candidates(paths: list[Path]) -> str:
    return ", ".join(p.name for p in paths)


def _ambiguous(directory: Path, pattern: str, matches: list[Path]) -> None:
    raise OrgFileDiscoveryError(
        f"ambiguous task files in {directory}: {_format_candidates(matches)} "
        f"match {pattern}; use --file or rename the intended file to tasks.org"
    )


def _preferred_task_file_in(directory: Path) -> Path | None:
    for name in PRIMARY_PROBE_NAMES:
        candidate = directory / name
        if candidate.is_file():
            return candidate

    task_files = sorted(p for p in directory.glob("*.task.org") if p.is_file())
    if len(task_files) == 1:
        return task_files[0]
    if len(task_files) > 1:
        _ambiguous(directory, "*.task.org", task_files)

    compat_canonical = directory / "TODO.org"
    if compat_canonical.is_file():
        return compat_canonical

    compat_todo_files = sorted(
        p for p in directory.glob("TODO*.org")
        if (
            p.is_file()
            and p.name != "TODO.org"
            and not is_private_org_file(p)
        )
    )
    if len(compat_todo_files) == 1:
        return compat_todo_files[0]
    if len(compat_todo_files) > 1:
        _ambiguous(directory, "TODO*.org", compat_todo_files)

    for name in COMPAT_PROBE_NAMES:
        candidate = directory / name
        if candidate.is_file():
            return candidate

    return None


def preferred_task_file_in(directory: Path) -> Path | None:
    """The canonical task file in one directory, if any.

    Stricter than :func:`discover_org_file`: it never falls back to "exactly one
    generic ``*.org``", so callers can use it to ask whether a directory looks
    like a project root.
    """
    return _preferred_task_file_in(directory)


def _walk_up(start: Path) -> list[Path]:
    directory = start.resolve()
    return [directory, *directory.parents]


def resolve_org_file_with_provenance() -> tuple[Path | None, str | None]:
    """Find the default org file from the current directory and its provenance.

    Returns ``(path, provenance_description)``.
    """
    env = os.environ.get("ORTASK_FILE")
    if env:
        return Path(env), f"environment variable ORTASK_FILE={env}"

    cwd = Path.cwd()
    for directory in _walk_up(cwd):
        found = _preferred_task_file_in(directory)
        if found is not None:
            prov = f"probed in {directory}" if directory != cwd else "probed in ."
            return _relative_to_cwd(found), prov

    org_files = sorted(
        p for p in cwd.glob("*.org")
        if p.is_file() and not is_private_org_file(p)
    )
    if len(org_files) == 1:
        return Path(org_files[0].name), "generic *.org in ."
    if len(org_files) > 1:
        _ambiguous(cwd, "*.org", org_files)

    return None, None


def resolve_org_file() -> Path | None:
    """Find the default org file from the current directory.

    1. ORTASK_FILE env var
    2. Walk upward for tasks.org, task.org, exactly one *.task.org, and
       compatibility names
    3. Use exactly one generic *.org file in the original cwd
    """
    path, _ = resolve_org_file_with_provenance()
    return path


def discover_org_file(directory: Path) -> Path | None:
    """Probe one directory for its task file (no env var, no parent walk).

    Used by ``projmgr.py add`` to register an arbitrary project directory
    without accidentally selecting a parent project's task file.
    """
    found = _preferred_task_file_in(directory)
    if found is not None:
        return found

    org_files = sorted(
        p for p in directory.glob("*.org")
        if p.is_file() and not is_private_org_file(p)
    )
    if len(org_files) == 1:
        return org_files[0]
    if len(org_files) > 1:
        _ambiguous(directory, "*.org", org_files)
    return None


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------

class AmbiguousTask(LookupError):
    """Raised when a selector matches more than one task heading.

    ``matches`` holds the candidates in source order, so callers can report
    their lines. A lookup never silently picks the first one.
    """

    def __init__(self, selector: str, matches: list[TodoItem]) -> None:
        self.selector = selector
        self.matches = matches
        lines = ", ".join(line_ref(item.line_num) for item in matches)
        super().__init__(f"{selector} is ambiguous; matching headings: {lines}")


def normalize_id(raw: str) -> str:
    """Expand shorthand numeric IDs while preserving explicit forms.

    ``lLINE`` selectors and the hyphenated ``tb-``/``tc-``/``th-`` forms pass
    through unchanged.
    """
    if LINE_SELECTOR_RE.match(raw) or TASK_ID_RE.match(raw):
        return raw
    if raw.startswith(("tb-", "tc-", "th-")):
        return raw
    if BARE_WEEK_ID_RE.match(raw):
        return "tw" + raw
    if WEEK_ID_RE.match(raw):
        return raw
    if raw.startswith("w") and WEEK_ID_RE.match("t" + raw):
        return "t" + raw
    if not raw.startswith("t"):
        raw = "t" + raw
    if WEEK_ID_RE.match(raw):
        return raw
    if NUMERIC_ID_RE.match(raw):
        return raw
    parts = raw[1:].split(".")
    # Zero-pad the top-level number to 4 digits
    parts[0] = parts[0].zfill(4)
    return "t" + ".".join(parts)


def filter_items(
    items: list[TodoItem],
    *,
    state: str = "all",
    root_only: bool = False,
    max_items: int | None = None,
) -> list[TodoItem]:
    root_level = min((t.level for t in items), default=2)
    result = items
    if state == "todo":
        result = [t for t in result if t.state == "TODO"]
    elif state == "done":
        result = [t for t in result if t.state in TERMINAL_STATES]
    if root_only:
        result = [t for t in result if t.level == root_level]
    if max_items is not None:
        result = result[:max_items]
    return result


def find_by_id(items: list[TodoItem], task_id: str) -> TodoItem | None:
    """Resolve an identifier or ``lLINE`` selector to exactly one task.

    Returns ``None`` when nothing matches. Raises :class:`AmbiguousTask` when an
    identifier names more than one heading. An ``lLINE`` selector matches only
    a task heading on that 1-based line.
    """
    line_match = LINE_SELECTOR_RE.match(task_id)
    if line_match:
        line_num = int(line_match.group("line")) - 1
        if line_num < 0:
            return None
        return next((item for item in items if item.line_num == line_num), None)
    target = canonical_id(task_id)
    matches = [
        item for item in items
        if item.id is not None and canonical_id(item.id) == target
    ]
    if len(matches) > 1:
        raise AmbiguousTask(task_id, matches)
    return matches[0] if matches else None


def display_id(item: TodoItem) -> str:
    """How a task is labeled in lists: never ``None``.

    A task without an identifier shows its ``lLINE`` selector, and a task whose
    identifier clashes shows the identifier with the selector that does name
    it uniquely.
    """
    if item.id is None:
        return line_ref(item.line_num)
    if item.clash:
        return f"{item.id}!{line_ref(item.line_num)}"
    return item.id


def subtree_end(lines: list[str], line_num: int, level: int) -> int:
    """Index of the first heading at or above ``level`` after ``line_num``."""
    for index in range(line_num + 1, len(lines)):
        match = ORG_HEADING_RE.match(lines[index])
        if match and len(lines[index]) - len(lines[index].lstrip("*")) <= level:
            return index
    return len(lines)


def descendant_items(
    items: list[TodoItem], root: TodoItem, lines: list[str]
) -> list[TodoItem]:
    """Tasks inside ``root``'s Org subtree, by heading ancestry, not ID prefix.

    Intervening non-task headings do not end the subtree; only a heading at or
    above the root's level does.
    """
    end = subtree_end(lines, root.line_num, root.level)
    return [
        item for item in items
        if root.line_num < item.line_num < end
    ]


def parent_item(
    items: list[TodoItem], child: TodoItem, lines: list[str]
) -> TodoItem | None:
    """The nearest enclosing task heading of ``child``, or ``None``."""
    candidates = [
        item for item in items
        if item.line_num < child.line_num and item.level < child.level
        and child.line_num < subtree_end(lines, item.line_num, item.level)
    ]
    return max(candidates, key=lambda item: item.line_num) if candidates else None


def line_mapping(old_text: str, new_text: str) -> dict[int, int]:
    """Map zero-based line indices of ``old_text`` to ``new_text``.

    Lines in unchanged runs map exactly; lines in a replaced run map by
    position within it, which follows a heading through an edit of that same
    heading. Inserted and deleted lines have no mapping.
    """
    mapping: dict[int, int] = {}
    matcher = difflib.SequenceMatcher(
        None, old_text.splitlines(), new_text.splitlines(), autojunk=False
    )
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in {"equal", "replace"}:
            for offset in range(min(i2 - i1, j2 - j1)):
                mapping[i1 + offset] = j1 + offset
    return mapping


def remap_ref(old_text: str, new_text: str, ref: str | None) -> str | None:
    """Follow one task's ``ref`` from ``old_text`` into ``new_text``.

    This is the session identity for a task the interactive UI is holding:
    ``ref`` may be an ``lLINE`` selector that a later edit shifts, or an
    identifier the edit first assigned. A unique identifier is followed
    wherever it moved; otherwise the texts are aligned. Returns ``None`` when
    the task cannot be found with confidence, rather than guessing.
    """
    if ref is None or old_text == new_text:
        return ref
    try:
        item = find_by_id(parse_org(old_text), ref)
    except AmbiguousTask:
        return None
    if item is None:
        return None
    new_items = parse_org(new_text)
    if item.id is not None:
        same = [
            other for other in new_items
            if other.id is not None
            and canonical_id(other.id) == canonical_id(item.id)
        ]
        if len(same) == 1 and not item.clash:
            return same[0].ref
    target = line_mapping(old_text, new_text).get(item.line_num)
    moved = next((other for other in new_items if other.line_num == target), None)
    if moved is None:
        return None
    if item.id is not None and moved.id != item.id:
        return None
    return moved.ref


def build_org_heading(item: TodoItem) -> str:
    """Render a TodoItem back into a single org heading line."""
    stars = "*" * item.level
    parts = [stars, item.state]
    if item.priority:
        parts.append(f"[#{item.priority}]")
    if item.id is not None:
        parts.append(item.id)
    if item.text:
        parts.append(item.text)
    line = " ".join(parts)
    if item.tags:
        line += f"  :{item.tags}:"
    return line


# ---------------------------------------------------------------------------
# Writer — atomic file replacement
# ---------------------------------------------------------------------------

def atomic_write(path: Path, content: str) -> None:
    target = path.resolve() if path.is_symlink() else path
    fd, tmp = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_pair(
    first_path: Path,
    first_content: str,
    second_path: Path,
    second_content: str,
) -> None:
    """Replace two files, restoring the first if the second write fails.

    Callers should put the copy/destination first and the destructive source
    edit second. A process crash can still interrupt two filesystem replaces,
    but ordinary write failures cannot lose or duplicate the moved content.
    """
    first_target = first_path.resolve() if first_path.is_symlink() else first_path
    first_existed = first_target.exists()
    previous_first = (
        first_target.read_text(encoding="utf-8") if first_existed else None
    )

    atomic_write(first_path, first_content)
    try:
        atomic_write(second_path, second_content)
    except BaseException:
        try:
            if first_existed:
                assert previous_first is not None
                atomic_write(first_path, previous_first)
            else:
                first_target.unlink(missing_ok=True)
        except BaseException as rollback_error:
            raise RuntimeError(
                f"second write failed and rollback of {first_path} also failed"
            ) from rollback_error
        raise


def lines_to_text(lines: list[str]) -> str:
    """Join task lines into file text with a single trailing newline."""
    return "\n".join(lines) + "\n" if lines else ""


def write_lines(path: Path, lines: list[str]) -> None:
    atomic_write(path, lines_to_text(lines))


# ---------------------------------------------------------------------------
# External editor
# ---------------------------------------------------------------------------

_EDITOR_LINE_FLAG = {
    "vi": "plus",
    "vim": "plus",
    "nvim": "plus",
    "less": "plus",
    "emacs": "plus",
    "emacsclient": "plus",
    "nano": "plus",
    "pico": "plus",
    "code": "goto",
    "codium": "goto",
}


def editor_argv(path: Path, line: int | None = None) -> list[str] | None:
    """Build the argv for opening ``path`` in the user's editor.

    ``VISUAL`` wins over ``EDITOR``, and the value is split with :mod:`shlex` so
    settings that carry arguments (``EDITOR="emacs -nw"``) work. ``line`` is
    1-based and only added for editors known to accept it. Returns ``None`` when
    neither variable is set to anything useful.
    """
    editor = os.environ.get("VISUAL") or os.environ.get("EDITOR")
    if not editor:
        return None
    parts = shlex.split(editor)
    if not parts:
        return None
    if line is None:
        return parts + [str(path)]
    style = _EDITOR_LINE_FLAG.get(Path(parts[0]).name)
    if style == "plus":
        return parts + [f"+{line}", str(path)]
    if style == "goto":
        return parts + ["--goto", f"{path}:{line}"]
    return parts + [str(path)]
