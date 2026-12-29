"""Shared menu rendering helpers for interactive ortask tools."""

from __future__ import annotations

import asyncio
import os
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from .core import TERMINAL_STATES

try:
    from rich.console import Console
    from rich.markup import escape as rich_escape
    from rich.table import Table
except ImportError:  # pragma: no cover - optional interactive dependency
    Console = None
    Table = None

    def rich_escape(text: str) -> str:
        return text

try:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.application import Application, run_in_terminal
    from prompt_toolkit.document import Document
    from prompt_toolkit.filters import Condition
    from prompt_toolkit.formatted_text import FormattedText, split_lines
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout import (
        DynamicContainer,
        FormattedTextControl,
        HSplit,
        Layout,
        ScrollOffsets,
        Window,
    )
    from prompt_toolkit.output.defaults import create_output
    from prompt_toolkit.styles import Style
    from prompt_toolkit.utils import get_cwidth
    from prompt_toolkit.widgets import TextArea
except ImportError:  # pragma: no cover - optional interactive dependency
    PromptSession = None
    Application = None
    run_in_terminal = None
    Document = None
    Condition = None
    FormattedText = None
    split_lines = None
    KeyBindings = None
    DynamicContainer = None
    FormattedTextControl = None
    HSplit = None
    Layout = None
    ScrollOffsets = None
    Window = None
    create_output = None
    Style = None
    get_cwidth = len
    TextArea = None


@dataclass(frozen=True)
class MenuRow:
    number: int
    status: str
    text: str
    tree_depth: int = 0
    disclosure: str | None = None
    #: Dim display-only text after ``text``, such as a dependency marker.
    note: str = ""


@dataclass(frozen=True)
class ProjectRow:
    """One row of a numbered project list.

    ``detail`` is whatever the surface showing the list cares about — open task
    counts for the navigator, directories for ``cdproj`` — plus any note the
    reader needs (no task file yet, a broken link).
    """

    number: int
    name: str
    detail: str


@dataclass(frozen=True)
class MenuResult:
    """Outcome of one menu interaction in an :class:`InlineMenuSession`.

    ``action`` is ``"select"``, ``"back"``, ``"exit"``, or a custom action
    name supplied by the caller (e.g. ``"edit"``, ``"toggle"``). ``index`` is
    the 0-based highlighted row index, or ``None`` for ``"back"``/``"exit"``.
    """

    action: str
    index: int | None


@dataclass(frozen=True)
class MenuAction:
    """One selector action, including its discoverable help description."""

    name: str
    key_label: str
    description: str


@dataclass(frozen=True)
class ExitActionResult:
    """Outcome of one application-owned exit preparation or persistence step."""

    success: bool
    message: str = ""


@dataclass(frozen=True)
class ExitConcern:
    """Application-owned state that must be resolved before a dirty exit."""

    label: str
    dirty: bool = False
    prepare: Callable[[], ExitActionResult] | None = None
    save: Callable[[], ExitActionResult] | None = None
    discard: Callable[[], ExitActionResult] | None = None


@dataclass
class MenuView:
    """One view rendered inside a persistent :class:`InlineMenuSession`."""

    rows: list[MenuRow]
    on_result: Callable[["InlineMenuSession", MenuResult], None]
    title: str = ""
    summary: str = ""
    #: Context pinned to the top right, opposite the title — a registry path, a
    #: source file: something the reader wants available but not in the way. It
    #: rides the title line rather than the summary line because a title is
    #: short and fixed, so it neither crowds nor flickers as a selection moves.
    #: It is also the part dropped when the terminal is too narrow, so no
    #: essential context belongs here.
    title_right: str = ""
    preamble: str = ""
    instruction: str = ""
    empty_text: str = "(no tasks)"
    actions: dict[str, MenuAction] = field(default_factory=dict)
    select_help: str = "Open the highlighted item"
    back_help: str = "Back one level (exit at the top level)"
    #: Extra help lines explaining what rows show, after the key bindings.
    help_notes: list[tuple[str, str]] = field(default_factory=list)
    selected_index: int = 0
    on_resume: Callable[["InlineMenuSession"], None] | None = None
    on_back: Callable[["InlineMenuSession"], bool] | None = None
    status_text: Callable[[], str] | None = None
    is_dirty: Callable[[], bool] | None = None
    exit_owner: Any = None
    exit_label: str = ""
    prepare_exit: Callable[[], ExitActionResult] | None = None
    mark_exit_saved: Callable[[], None] | None = None
    discard_exit: Callable[[], None] | None = None
    filter_rows: Callable[[str], list[MenuRow]] | None = None
    filter_text: str = ""
    filter_prompt: str = "Filter: "

    def clamp_selection(self) -> None:
        if not self.rows:
            self.selected_index = 0
            return
        self.selected_index = min(max(self.selected_index, 0), len(self.rows) - 1)


@dataclass
class TextInputView:
    """One focused single-line input view in an :class:`InlineMenuSession`."""

    text: str
    on_accept: Callable[["InlineMenuSession", str], None]
    title: str = ""
    summary: str = ""
    prompt: str = "Text> "
    instruction: str = "Enter accept · Esc cancel · C-g help"
    accept_help: str = "Accept the edited text"
    cancel_help: str = "Cancel without changing the task"


@dataclass
class MultilineInputView:
    """One focused multiline input view in an :class:`InlineMenuSession`."""

    text: str
    on_accept: Callable[["InlineMenuSession", str], None]
    title: str = ""
    summary: str = ""
    instruction: str = "Enter newline · Ctrl-S apply · Esc cancel · C-g help"
    accept_help: str = "Apply the edited text"
    cancel_help: str = "Cancel without changing the task"


@dataclass
class WorkspaceView:
    """A persistent view composed from application-owned focusable controls."""

    container: Any
    focus_targets: list[Any]
    on_save: Callable[["InlineMenuSession"], None]
    title: str = ""
    title_right: str = ""
    summary: str = ""
    navigation_targets: dict[int, Any] = field(default_factory=dict)
    scroll_field: Callable[[int], bool] | None = None
    instruction: str | Callable[[], str] = "Tab fields · Ctrl-S save · Esc back · C-g help"
    editing_instruction: str | Callable[[], str] = (
        "EDITING FIELD · arrows edit · Esc finish · Ctrl-S save · C-g help"
    )
    dirty_label: str = "TASK EDITED"
    help_entries: list[tuple[str, str]] = field(default_factory=list)
    edit_focus_indices: frozenset[int] = frozenset()
    multiline_edit_focus_indices: frozenset[int] = frozenset()
    focused_index: int = 0
    editing_index: int | None = None
    is_dirty: Callable[[], bool] | None = None
    on_back: Callable[["InlineMenuSession"], bool] | None = None
    on_resume: Callable[["InlineMenuSession"], None] | None = None
    status_text: Callable[[], str] | None = None
    choice_focus_indices: frozenset[int] = frozenset()
    on_choice_change: (
        Callable[["InlineMenuSession", int, int], None] | None
    ) = None
    list_focus_indices: frozenset[int] = frozenset()
    list_page_size: int = 5
    on_list_move: (
        Callable[["InlineMenuSession", int, int], None] | None
    ) = None
    activate_focus_indices: frozenset[int] = frozenset()
    on_activate: Callable[["InlineMenuSession", int], None] | None = None
    #: Rows wanted beyond the session's height, up to the terminal's.
    extra_height: Callable[[], int] | None = None
    on_external: Callable[["InlineMenuSession"], None] | None = None
    on_roadmap: Callable[["InlineMenuSession"], None] | None = None
    exit_owner: Any = None
    exit_label: str = ""
    prepare_exit: Callable[[], ExitActionResult] | None = None
    mark_exit_saved: Callable[[], None] | None = None
    discard_exit: Callable[[], None] | None = None

    def focus_target(self) -> Any:
        """A field may share a display window until its editor opens."""
        if self.editing_index is None and self.focused_index in self.navigation_targets:
            return self.navigation_targets[self.focused_index]
        return self.focus_targets[self.focused_index]

    def clamp_focus(self) -> None:
        if not self.focus_targets:
            raise ValueError("workspace view requires at least one focus target")
        self.focused_index %= len(self.focus_targets)
        if self.editing_index != self.focused_index:
            self.editing_index = None


InlineView = MenuView | TextInputView | MultilineInputView | WorkspaceView


class ContextCancelled(Exception):
    """Raised when Esc cancels the current menu context."""


# A terminal reports Esc as "\x1b", which is also how an arrow or Meta key
# starts, so prompt_toolkit holds the byte for `ttimeoutlen` before ruling out
# a longer sequence. Its 0.5s default is long enough that Esc reads as a hang
# next to the b and q that leave the same view instantly. 50ms stays under the
# span where a keystroke still feels immediate, and is still far wider than the
# gap between bytes of one sequence, which a terminal emits in a single write.
ESCAPE_FLUSH_SECONDS = 0.05
ESCAPE_FLUSH_ENV = "ORTASK_ESC_TIMEOUT"


def escape_flush_seconds() -> float:
    """How long to wait for the rest of an escape sequence before calling it Esc.

    A link slow enough to split one sequence across reads needs a wider window
    than a local terminal, and only the person on that link can say how wide,
    hence the override. An unusable value leaves the default in place rather
    than disabling arrow keys.
    """
    override = os.environ.get(ESCAPE_FLUSH_ENV)
    if override:
        try:
            seconds = float(override)
        except ValueError:
            return ESCAPE_FLUSH_SECONDS
        if seconds > 0:
            return seconds
    return ESCAPE_FLUSH_SECONDS


RICH_CONSOLE = Console() if Console is not None else None
PROMPT_STYLE = (
    Style.from_dict(
        {
            "field.label": "ansicyan bold",
            "field.separator": "ansibrightblack",
        }
    )
    if Style is not None
    else None
)
SELECT_STYLE = (
    Style.from_dict(
        {
            "title": "bold",
            "summary": "ansibrightblack",
            # Selected-row highlight bar. The whole line takes a bright, solid
            # state hue with black text, so the selection reads as one
            # continuous bar (gold for TODO, green for DONE) and every part of
            # the line — the label included — stays legible, rather than the
            # label sitting same-color-on-same-color. Hex values are exact
            # xterm-256 palette entries (214/34/250/37) so they map cleanly at
            # 256 colors.
            "selected.todo": "bg:#ffaf00 fg:#000000",
            "selected.done": "bg:#00af00 fg:#000000",
            "selected.other": "bg:#bcbcbc fg:#000000",
            "selected.project": "bg:#00afaf fg:#000000",
            "status.todo": "ansiyellow",
            "status.done": "ansigreen",
            "status.other": "ansibrightblack",
            "project.name": "ansicyan",
            "help.heading": "bold",
            "help.key": "ansicyan bold",
            "field.label": "ansicyan bold",
            "task.credit": "ansibrightblue bold",
            "field.editing": "bg:#005f5f fg:#ffffff bold",
            "choice.focused": "bg:#00afaf fg:#000000 bold",
            "input.prompt": "ansicyan bold",
            "exit.prompt": "reverse bold",
            "hint": "ansibrightblack",
            "dim": "ansibrightblack",
        }
    )
    if Style is not None
    else None
)


def line_editing_available() -> bool:
    """True when ``prompt_text`` can prefill a default for in-place editing."""
    return _prompt_available()


def _prompt_available() -> bool:
    return (
        PromptSession is not None
        and FormattedText is not None
        and KeyBindings is not None
        and create_output is not None
        and sys.stdin.isatty()
    )


def _prompt_session() -> PromptSession:
    output = create_output()
    if hasattr(output, "enable_cpr"):
        output.enable_cpr = False
    session = PromptSession(style=PROMPT_STYLE, output=output)
    session.app.ttimeoutlen = escape_flush_seconds()
    return session


def _cancel_bindings() -> KeyBindings:
    bindings = KeyBindings()

    @bindings.add("escape", eager=True)
    def _cancel(event) -> None:
        event.app.exit(exception=ContextCancelled())

    return bindings


def _message(label: str):
    return FormattedText(
        [
            ("class:field.label", label),
            ("class:field.separator", "> "),
        ]
    )


def prompt_text(label: str, default: str = "") -> str:
    """Prompt for one line; Esc cancels the current context when available.

    ``default`` is prefilled for editing when prompt_toolkit is available; the
    plain fallback shows it and returns it for an empty answer.
    """
    if _prompt_available():
        try:
            return _prompt_session().prompt(
                _message(label),
                default=default,
                key_bindings=_cancel_bindings(),
                complete_while_typing=False,
                enable_history_search=True,
            ).strip()
        except (EOFError, KeyboardInterrupt) as exc:
            raise ContextCancelled() from exc

    shown = f" [{default}]" if default else ""
    answer = input(f"{label}{shown}> ").strip()
    if answer == "\x1b":
        raise ContextCancelled()
    return answer or default


def interactive_select_available() -> bool:
    """True when the prompt_toolkit highlight-bar selector can run.

    Requires prompt_toolkit and an interactive terminal on both stdin and
    stdout. Callers fall back to the plain numbered menu otherwise.
    """
    return (
        Application is not None
        and KeyBindings is not None
        and FormattedTextControl is not None
        and DynamicContainer is not None
        and HSplit is not None
        and Window is not None
        and Layout is not None
        and ScrollOffsets is not None
        and Condition is not None
        and TextArea is not None
        and sys.stdin.isatty()
        and sys.stdout.isatty()
    )


#: Row labels that mark a project rather than a task. The surfaces that list
#: projects label their rows differently on purpose — see ``docs/projmgr.md``
#: — so the styling keys off the category, not off one spelling.
PROJECT_ROW_LABELS = frozenset({"PROJECT", "PROJ", "CD"})


def _status_class(status: str) -> str:
    if status == "TODO":
        return "class:status.todo"
    if status == "DONE":
        return "class:status.done"
    if status in PROJECT_ROW_LABELS:
        return "class:project.name"
    return "class:status.other"


def _selected_bar(status: str) -> str:
    """Selection-bar class for a highlighted row, keyed to its row status.

    Mirrors :func:`_status_class`: TODO rows get the gold bar, DONE rows the
    green bar, PROJECT rows cyan, and anything else the neutral gray bar. The
    bar color (plus black text) carries the row type on the selection, so the
    per-label foreground is dropped there.
    """
    if status == "TODO":
        return "selected.todo"
    if status == "DONE":
        return "selected.done"
    if status in PROJECT_ROW_LABELS:
        return "selected.project"
    return "selected.other"


def _selector_help(
    actions: dict[str, MenuAction],
    *,
    select_help: str,
    back_help: str,
    exit_help: str | None = None,
    notes: list[tuple[str, str]] | None = None,
    filtering: bool = False,
    columns: int | None = None,
) -> FormattedText:
    entries = [
        ("↑/↓" if filtering else "↑/↓, j/k", "Move the highlight"),
        ("Enter", select_help),
    ]
    if filtering:
        entries.append(("Typing", "Filter the list"))
    seen_actions: set[tuple[str, str]] = set()
    # Save, undo, and redo lead, so they are visible before any scrolling.
    for action in sorted(
        actions.values(), key=lambda one: one.name not in {"save", "undo", "redo"}
    ):
        entry = (action.key_label, action.description)
        if entry not in seen_actions:
            entries.append(entry)
            seen_actions.add(entry)
    entries.extend(notes or [])
    back_key = "Esc/q" if "b" in actions else "Esc/b/q"
    entries.extend(
        [
            ("C-g", "Show or close this help"),
            ("Esc" if filtering else back_key, back_help),
        ]
    )
    if exit_help is not None:
        entries.append(("C-x", exit_help))
    return _command_help(entries, columns)


def _text_input_help(
    view: TextInputView | MultilineInputView,
    *,
    exit_help: str | None = None,
    columns: int | None = None,
) -> FormattedText:
    edit_help = "Edit the field"
    accept_key = "Enter"
    entries: list[tuple[str, str]] = []
    if isinstance(view, MultilineInputView):
        edit_help = "Edit the task body"
        accept_key = "Ctrl-S"
        entries.append(("Enter", "Insert a newline"))
    entries = [
        ("Typing", edit_help),
        *entries,
        (accept_key, view.accept_help),
        ("Esc", view.cancel_help),
        ("C-g", "Show or close this help"),
    ]
    if exit_help is not None:
        entries.append(("C-x", exit_help))
    return _command_help(entries, columns)


def _workspace_help(
    view: WorkspaceView,
    *,
    exit_help: str | None = None,
    columns: int | None = None,
) -> FormattedText:
    entries = (
        list(view.help_entries)
        if view.help_entries
        else [
            ("Typing", "Edit the focused field"),
            ("Tab/Shift-Tab", "Move between fields"),
            ("Ctrl-S", "Save workspace edits"),
            ("Esc", "Return, warning first if edits are unsaved"),
            ("C-g", "Show or close this help"),
        ]
    )
    if exit_help is not None:
        entries.append(("C-x", exit_help))
    return _command_help(entries, columns)


def _command_help(
    entries: list[tuple[str, str]], columns: int | None = None
) -> FormattedText:
    """Lay out key/description pairs, wrapping descriptions to ``columns``."""
    key_width = max(len(key) for key, _ in entries)
    indent = key_width + 4
    fragments: list[tuple[str, str]] = [
        ("[SetCursorPosition]", ""),
        ("class:help.heading", "Interactive help\n"),
        ("class:dim", "Commands available in this menu\n\n"),
    ]
    for key, description in entries:
        fragments.append(("class:help.key", f"  {key:<{key_width}}"))
        lines = [description]
        if columns is not None:
            # Too narrow to wrap usefully: keep a floor and let the rest clip.
            lines = textwrap.wrap(description, max(columns - indent, 20))
        text = ("\n" + " " * indent).join(lines)
        fragments.append(("", f"  {text}\n"))
    fragments.append(
        ("class:dim", "\n  While help is open, C-g/Esc/b/q/Enter closes it.\n")
    )
    return FormattedText(fragments)


def _render_menu_rows(
    rows: list[MenuRow],
    selected_index: int,
    *,
    empty_text: str = "(no tasks)",
    columns: int | None = None,
) -> FormattedText:
    fragments: list[tuple[str, str]] = []
    if not rows:
        fragments.append(("class:dim", f"  {empty_text}\n"))
    for index, row in enumerate(rows):
        selected = index == selected_index
        cursor = "▶ " if selected else "  "
        tree_prefix = ""
        if row.disclosure is not None:
            tree_prefix = f"{'  ' * row.tree_depth}{row.disclosure} "
        note = f" {row.note}" if row.note else ""
        prefix = f"{cursor}{row.number:>2}  {row.status:<6}  {tree_prefix}"
        text = row.text
        if note and columns is not None:
            available = columns - get_cwidth(prefix + note)
            if 0 < available < get_cwidth(text):
                width = 0
                for end, char in enumerate(text):
                    width += get_cwidth(char)
                    if width >= available:
                        text = text[:end] + "…"
                        break
        if selected:
            bar = _selected_bar(row.status)
            line = f"{prefix}{text}{note}\n"
            fragments.append(("[SetCursorPosition]", ""))
            fragments.append((f"class:{bar}", line))
        else:
            fragments.append(("", f"{cursor}{row.number:>2}  "))
            fragments.append((_status_class(row.status), f"{row.status:<6}"))
            fragments.append(("", f"  {tree_prefix}{text}"))
            if note:
                fragments.append(("class:dim", note))
            fragments.append(("", "\n"))
    return FormattedText(fragments)


class InlineMenuSession:
    """Run a stack of menu views in one bounded prompt_toolkit application."""

    DEFAULT_HEIGHT = 20
    HEADER_ROWS = 3
    FOOTER_ROWS = 2
    MINIMUM_HEIGHT = 6
    RESERVED_TERMINAL_ROWS = 1
    TRANSIENT_MESSAGE_SECONDS = 2.0

    def __init__(
        self,
        initial_view: InlineView,
        *,
        action_keys: Iterable[str] = (),
        height: int = DEFAULT_HEIGHT,
        final_message: str = "Session closed",
        exit_name: str | None = None,
        exit_concerns: Callable[[], Iterable[ExitConcern]] | None = None,
        on_poll: Callable[["InlineMenuSession"], None] | None = None,
        poll_interval: float = 0.5,
        input: Any = None,
        output: Any = None,
    ) -> None:
        if Application is None:
            raise RuntimeError("prompt_toolkit is required for interactive menus")

        if isinstance(initial_view, MenuView):
            initial_view.clamp_selection()
        elif isinstance(initial_view, WorkspaceView):
            initial_view.clamp_focus()
        self.views: list[InlineView] = [initial_view]
        self.requested_height = max(height, self.MINIMUM_HEIGHT)
        self.effective_height = self.requested_height
        self.help_visible = False
        self.help_offset = 0
        self.message: str | None = None
        self._message_generation = 0
        self._message_task: Any = None
        self.final_message = final_message
        self.exit_name = exit_name
        self.exit_concerns = exit_concerns
        self._exit_pending_concerns: tuple[ExitConcern, ...] | None = None
        self.error: str | None = None
        self.on_poll = on_poll

        bindings = KeyBindings()
        normal_interaction = Condition(
            lambda: self._exit_pending_concerns is None
        )
        exit_prompt_active = ~normal_interaction
        menu_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, MenuView)
        )
        unfiltered_menu_active = menu_active & Condition(
            lambda: self.current_view.filter_rows is None
        )
        singleline_input_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, TextInputView)
        )
        multiline_input_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, MultilineInputView)
        )
        workspace_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, WorkspaceView)
        )
        workspace_navigation_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, WorkspaceView)
            and self.current_view.editing_index is None
        )
        workspace_external_active = workspace_navigation_active & Condition(
            lambda: self.current_view.on_external is not None
        )
        workspace_roadmap_active = workspace_navigation_active & Condition(
            lambda: self.current_view.on_roadmap is not None
        )
        workspace_begin_edit_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, WorkspaceView)
            and self.current_view.editing_index is None
            and self.current_view.focused_index
            in self.current_view.edit_focus_indices
        )
        workspace_editable_navigation_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, WorkspaceView)
            and self.current_view.editing_index is None
            and self.current_view.focused_index
            in self.current_view.edit_focus_indices
        )
        workspace_editing_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, WorkspaceView)
            and self.current_view.editing_index
            == self.current_view.focused_index
        )
        workspace_finish_edit_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, WorkspaceView)
            and self.current_view.editing_index
            == self.current_view.focused_index
            and self.current_view.focused_index
            not in self.current_view.multiline_edit_focus_indices
            and self.current_view.focused_index
            not in self.current_view.list_focus_indices
        )
        workspace_direct_choice_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, WorkspaceView)
            and self.current_view.editing_index is None
            and self.current_view.on_choice_change is not None
            and self.current_view.focused_index
            in self.current_view.choice_focus_indices
            and self.current_view.focused_index
            not in self.current_view.edit_focus_indices
        )
        workspace_choice_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, WorkspaceView)
            and self.current_view.on_choice_change is not None
            and self.current_view.focused_index
            in self.current_view.choice_focus_indices
            and (
                self.current_view.editing_index
                == self.current_view.focused_index
                or self.current_view.focused_index
                not in self.current_view.edit_focus_indices
            )
        )
        workspace_activate_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, WorkspaceView)
            and self.current_view.on_activate is not None
            and self.current_view.focused_index
            in self.current_view.activate_focus_indices
            and (
                self.current_view.focused_index
                not in self.current_view.edit_focus_indices
                or self.current_view.editing_index
                == self.current_view.focused_index
            )
        )
        workspace_direct_leave_active = (
            workspace_direct_choice_active & ~workspace_activate_active
        )
        workspace_list_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(self.current_view, WorkspaceView)
            and self.current_view.editing_index
            == self.current_view.focused_index
            and self.current_view.on_list_move is not None
            and self.current_view.focused_index
            in self.current_view.list_focus_indices
        )
        input_active = normal_interaction & Condition(
            lambda: not self.help_visible
            and isinstance(
                self.current_view,
                (TextInputView, MultilineInputView),
            )
        )
        help_active = normal_interaction & Condition(lambda: self.help_visible)

        def move(delta: int) -> None:
            view = self.current_view
            assert isinstance(view, MenuView)
            if view.rows:
                view.selected_index = (
                    view.selected_index + delta
                ) % len(view.rows)

        @bindings.add("up", filter=menu_active)
        @bindings.add("k", filter=unfiltered_menu_active)
        def move_up(_event) -> None:
            move(-1)

        @bindings.add("down", filter=menu_active)
        @bindings.add("j", filter=unfiltered_menu_active)
        def move_down(_event) -> None:
            move(1)

        @bindings.add("enter", filter=menu_active)
        def select(_event) -> None:
            view = self.current_view
            assert isinstance(view, MenuView)
            index = view.selected_index if view.rows else None
            self._dispatch(MenuResult("select", index))

        @bindings.add("q", filter=unfiltered_menu_active)
        @bindings.add("b", filter=unfiltered_menu_active)
        @bindings.add("escape", filter=menu_active, eager=True)
        def back(event) -> None:
            view = self.current_view
            assert isinstance(view, MenuView)
            if event.data == "b" and "b" in view.actions:
                self._dispatch(MenuResult(view.actions["b"].name, view.selected_index))
            else:
                self.pop_view()

        @bindings.add("enter", filter=singleline_input_active, eager=True)
        def accept_text(_event) -> None:
            view = self.current_view
            assert isinstance(view, TextInputView)
            view.on_accept(self, self.text_area.text)

        @bindings.add("c-s", filter=multiline_input_active, eager=True)
        def accept_multiline_text(_event) -> None:
            view = self.current_view
            assert isinstance(view, MultilineInputView)
            view.on_accept(self, self.multiline_text_area.text)

        @bindings.add("escape", filter=input_active, eager=True)
        def cancel_text(_event) -> None:
            self.pop_view()

        def move_workspace_focus(delta: int, *, scroll: bool = False) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            self._replace_message(None)
            if scroll and view.scroll_field and view.scroll_field(delta):
                return
            view.editing_index = None
            view.focused_index = (
                view.focused_index + delta
            ) % len(view.focus_targets)
            self._focus_current_view()

        @bindings.add("up", filter=workspace_navigation_active, eager=True)
        @bindings.add(
            "left",
            filter=workspace_navigation_active & ~workspace_direct_choice_active,
            eager=True,
        )
        @bindings.add("k", filter=workspace_navigation_active, eager=True)
        def previous_workspace_field(_event) -> None:
            move_workspace_focus(-1, scroll=True)

        @bindings.add("down", filter=workspace_navigation_active, eager=True)
        @bindings.add(
            "right",
            filter=workspace_navigation_active & ~workspace_direct_choice_active,
            eager=True,
        )
        @bindings.add("j", filter=workspace_navigation_active, eager=True)
        def next_workspace_field_with_arrows(_event) -> None:
            move_workspace_focus(1, scroll=True)

        @bindings.add("c-i", filter=workspace_active, eager=True)
        def next_workspace_field(_event) -> None:
            move_workspace_focus(1)

        @bindings.add("s-tab", filter=workspace_active, eager=True)
        def previous_workspace_field_with_tab(_event) -> None:
            move_workspace_focus(-1)

        @bindings.add("enter", filter=workspace_begin_edit_active, eager=True)
        def begin_workspace_edit(_event) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            view.editing_index = view.focused_index
            self._replace_message(None)
            self._focus_current_view()
            self.application.invalidate()

        @bindings.add("enter", filter=workspace_finish_edit_active, eager=True)
        def finish_workspace_edit(_event) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            view.editing_index = None
            self._focus_current_view()
            self._replace_message(None)
            self.application.invalidate()

        @bindings.add(
            "<any>", filter=workspace_editable_navigation_active, eager=True
        )
        def require_explicit_workspace_edit(_event) -> None:
            self.set_transient_message("Press Enter to edit this field")

        def change_workspace_choice(delta: int) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            assert view.on_choice_change is not None
            view.on_choice_change(self, view.focused_index, delta)
            self.application.invalidate()

        @bindings.add("left", filter=workspace_choice_active, eager=True)
        def previous_workspace_choice(_event) -> None:
            change_workspace_choice(-1)

        @bindings.add("right", filter=workspace_choice_active, eager=True)
        @bindings.add(" ", filter=workspace_direct_choice_active, eager=True)
        def next_workspace_choice(_event) -> None:
            change_workspace_choice(1)

        def move_workspace_list(delta: int) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            assert view.on_list_move is not None
            view.on_list_move(self, view.focused_index, delta)
            self.application.invalidate()

        @bindings.add("up", filter=workspace_list_active, eager=True)
        @bindings.add("k", filter=workspace_list_active, eager=True)
        def previous_workspace_list_item(_event) -> None:
            move_workspace_list(-1)

        @bindings.add("down", filter=workspace_list_active, eager=True)
        @bindings.add("j", filter=workspace_list_active, eager=True)
        def next_workspace_list_item(_event) -> None:
            move_workspace_list(1)

        @bindings.add("pageup", filter=workspace_list_active, eager=True)
        def previous_workspace_list_page(_event) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            move_workspace_list(-view.list_page_size)

        @bindings.add("pagedown", filter=workspace_list_active, eager=True)
        def next_workspace_list_page(_event) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            move_workspace_list(view.list_page_size)

        @bindings.add("enter", filter=workspace_activate_active, eager=True)
        def activate_workspace_control(_event) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            assert view.on_activate is not None
            view.on_activate(self, view.focused_index)

        @bindings.add("c-s", filter=workspace_active, eager=True)
        def save_workspace(_event) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            view.on_save(self)

        @bindings.add("escape", filter=workspace_editing_active, eager=True)
        def finish_workspace_edit_with_escape(_event) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            view.editing_index = None
            self._focus_current_view()
            self._replace_message(None)
            self.application.invalidate()

        @bindings.add("e", filter=workspace_external_active, eager=True)
        def external_from_workspace(_event) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            assert view.on_external is not None
            view.on_external(self)

        @bindings.add("r", filter=workspace_roadmap_active, eager=True)
        def roadmap_from_workspace(_event) -> None:
            view = self.current_view
            assert isinstance(view, WorkspaceView)
            assert view.on_roadmap is not None
            view.on_roadmap(self)

        @bindings.add("q", filter=workspace_navigation_active, eager=True)
        @bindings.add("b", filter=workspace_navigation_active, eager=True)
        @bindings.add("escape", filter=workspace_navigation_active, eager=True)
        @bindings.add("enter", filter=workspace_direct_leave_active, eager=True)
        def leave_workspace(_event) -> None:
            self.pop_view()

        @bindings.add("q", filter=help_active, eager=True)
        @bindings.add("b", filter=help_active, eager=True)
        @bindings.add("escape", filter=help_active, eager=True)
        @bindings.add("enter", filter=help_active, eager=True)
        def close_help(_event) -> None:
            self.help_visible = False
            self._focus_current_view()
            self.application.invalidate()

        def scroll_help(delta: int) -> None:
            self.help_offset = min(
                max(self.help_offset + delta, 0), self._help_scroll_limit()
            )

        @bindings.add("up", filter=help_active, eager=True)
        @bindings.add("k", filter=help_active, eager=True)
        def help_up(_event) -> None:
            scroll_help(-1)

        @bindings.add("down", filter=help_active, eager=True)
        @bindings.add("j", filter=help_active, eager=True)
        def help_down(_event) -> None:
            scroll_help(1)

        @bindings.add("pageup", filter=help_active, eager=True)
        def help_page_up(_event) -> None:
            scroll_help(-max(self._body_rows() - 1, 1))

        @bindings.add("pagedown", filter=help_active, eager=True)
        def help_page_down(_event) -> None:
            scroll_help(max(self._body_rows() - 1, 1))

        @bindings.add("c-g", filter=normal_interaction, eager=True)
        def help_view(_event) -> None:
            self.help_visible = not self.help_visible
            self.help_offset = 0
            self._focus_current_view()
            self.application.invalidate()

        if self.exit_name is not None:

            @bindings.add("c-x", eager=True)
            def request_exit(_event) -> None:
                self.request_exit()

            @bindings.add("c-c", filter=exit_prompt_active, eager=True)
            def cancel_exit(_event) -> None:
                self._cancel_exit_prompt()

            @bindings.add("<any>", filter=exit_prompt_active, eager=True)
            def answer_exit(event) -> None:
                concerns = self._exit_pending_concerns
                if concerns is None:
                    return
                answer = event.data.casefold()
                if answer == "y":
                    self._save_concerns_and_exit(concerns)
                elif answer == "n":
                    self._discard_concerns_and_exit(concerns)

        def make_action(key: str):
            def handler(_event) -> None:
                view = self.current_view
                assert isinstance(view, MenuView)
                action = view.actions.get(key)
                if action is None:
                    return
                index = (
                    view.selected_index
                    if view.rows
                    else None
                )
                self._dispatch(MenuResult(action.name, index))

            return handler

        for key in dict.fromkeys(action_keys):
            bindings.add(key, filter=unfiltered_menu_active)(make_action(key))

        body_control = FormattedTextControl(
            self._render_body,
            focusable=True,
            show_cursor=False,
        )
        body_window = Window(
            body_control,
            always_hide_cursor=True,
            scroll_offsets=ScrollOffsets(top=1, bottom=1),
            wrap_lines=False,
        )
        self.body_control = body_control
        self.body_window = body_window
        self.text_area = TextArea(
            multiline=False,
            wrap_lines=False,
            prompt=self._render_input_prompt,
        )
        self.text_area.buffer.on_text_changed += self._input_changed
        self.filter_area = TextArea(
            multiline=False, wrap_lines=False, height=1,
            prompt=lambda: self.current_view.filter_prompt,
        )
        self.filter_area.buffer.on_text_changed += self._filter_changed
        self.filtered_body = HSplit([self.filter_area, body_window])
        self.multiline_text_area = TextArea(
            multiline=True,
            wrap_lines=False,
            scrollbar=True,
        )
        self.multiline_text_area.buffer.on_text_changed += self._input_changed
        if isinstance(initial_view, (TextInputView, MultilineInputView)):
            self._load_input(initial_view)
        body = DynamicContainer(self._active_body)
        root = HSplit(
            [
                Window(
                    FormattedTextControl(self._render_header),
                    height=self.HEADER_ROWS,
                    always_hide_cursor=True,
                    wrap_lines=False,
                ),
                body,
                Window(
                    FormattedTextControl(self._render_footer),
                    height=self.FOOTER_ROWS,
                    always_hide_cursor=True,
                    wrap_lines=False,
                ),
            ],
            height=lambda: self.effective_height,
        )
        focused_element = body_control
        if isinstance(initial_view, (TextInputView, MultilineInputView)):
            focused_element = self._input_area(initial_view)
        elif isinstance(initial_view, WorkspaceView):
            focused_element = initial_view.focus_target()
        elif initial_view.filter_rows is not None:
            self._load_filter(initial_view)
            focused_element = self.filter_area
        self.application = Application(
            layout=Layout(root, focused_element=focused_element),
            key_bindings=bindings,
            style=SELECT_STYLE,
            full_screen=False,
            erase_when_done=True,
            mouse_support=False,
            refresh_interval=poll_interval if on_poll is not None else None,
            terminal_size_polling_interval=0.5,
            before_render=self._before_render,
            input=input,
            output=output,
        )
        # Not an Application() argument; prompt_toolkit only exposes it as an
        # attribute. Esc is a first-class key here, so it cannot wait 0.5s.
        self.application.ttimeoutlen = escape_flush_seconds()

    @property
    def current_view(self) -> InlineView:
        return self.views[-1]

    def push_view(self, view: InlineView) -> None:
        if isinstance(view, MenuView):
            view.clamp_selection()
        elif isinstance(view, WorkspaceView):
            view.clamp_focus()
        self.views.append(view)
        self.help_visible = False
        self._replace_message(None)
        self._activate_current_view()
        self.application.invalidate()

    def replace_view(self, view: InlineView) -> None:
        if isinstance(view, MenuView):
            view.clamp_selection()
        elif isinstance(view, WorkspaceView):
            view.clamp_focus()
        self.views[-1] = view
        self.help_visible = False
        self._replace_message(None)
        self._activate_current_view()
        self.application.invalidate()

    def request_exit(self) -> None:
        """Exit immediately when safe; otherwise show the footer prompt."""
        if self.exit_name is None or self._exit_pending_concerns is not None:
            return
        concerns = (
            tuple(self.exit_concerns())
            if self.exit_concerns is not None
            else ()
        )
        if not any(concern.dirty for concern in concerns):
            self._finish_exit()
            return
        self._exit_pending_concerns = concerns
        self._replace_message(None)
        self.application.invalidate()

    def _exit_prompt(self) -> str:
        concerns = self._exit_pending_concerns or ()
        count = sum(concern.dirty for concern in concerns)
        subject = "modified file" if count == 1 else f"{count} modified files"
        return f"Save {subject}? Y Yes | N No | ^C Cancel"

    def _save_concerns_and_exit(
        self,
        concerns: tuple[ExitConcern, ...],
    ) -> None:
        for concern in concerns:
            if concern.prepare is None:
                continue
            result = concern.prepare()
            if not result.success:
                self._exit_failure(
                    result.message or f"Cannot save {concern.label}"
                )
                return

        saved: list[str] = []
        messages: list[str] = []
        for index, concern in enumerate(concerns):
            if not concern.dirty:
                continue
            if concern.save is None:
                self._exit_failure(f"Cannot save {concern.label}")
                return
            result = concern.save()
            if not result.success:
                pending = [
                    pending.label
                    for pending in concerns[index:]
                    if pending.dirty
                ]
                status = []
                if saved:
                    status.append(f"saved: {', '.join(saved)}")
                if pending:
                    status.append(f"pending: {', '.join(pending)}")
                suffix = f" · {' · '.join(status)}" if status else ""
                self._exit_failure(
                    (result.message or f"Cannot save {concern.label}") + suffix
                )
                return
            saved.append(concern.label)
            if result.message:
                messages.append(result.message)
        if messages:
            self.final_message = " · ".join(messages)
        self._finish_exit()

    def _discard_concerns_and_exit(
        self,
        concerns: tuple[ExitConcern, ...],
    ) -> None:
        messages: list[str] = []
        for concern in concerns:
            if not concern.dirty:
                continue
            if concern.discard is None:
                self._exit_failure(f"Cannot discard {concern.label}")
                return
            result = concern.discard()
            if not result.success:
                self._exit_failure(
                    result.message or f"Cannot discard {concern.label}"
                )
                return
            if result.message:
                messages.append(result.message)
        if messages:
            self.final_message = " · ".join(messages)
        self._finish_exit()

    def _cancel_exit_prompt(self) -> None:
        if self._exit_pending_concerns is None:
            return
        self._exit_pending_concerns = None
        self._replace_message(None)
        self._focus_current_view()
        self.application.invalidate()

    def _exit_failure(self, message: str) -> None:
        self._cancel_exit_prompt()
        self.set_transient_message(message)

    def _finish_exit(self) -> None:
        self._exit_pending_concerns = None
        self.help_visible = False
        self._replace_message(self.final_message)
        self._activate_current_view()
        self.application.erase_when_done = False
        self.application.exit(result=MenuResult("exit", None))

    def pop_view(self, *, message: str | None = None) -> None:
        self.help_visible = False
        self._replace_message(None)
        if message is not None:
            self.final_message = message
        if len(self.views) == 1 and self.exit_name is not None:
            self.request_exit()
            return
        active = self.current_view
        on_back = (
            active.on_back
            if isinstance(active, (MenuView, WorkspaceView))
            else None
        )
        if on_back is not None and not on_back(self):
            self.application.invalidate()
            return
        if len(self.views) == 1:
            self._replace_message(self.final_message)
            self.application.erase_when_done = False
            self.application.exit(result=MenuResult("back", None))
            return
        self.views.pop()
        resumed = self.current_view
        if (
            isinstance(resumed, (MenuView, WorkspaceView))
            and resumed.on_resume is not None
        ):
            resumed.on_resume(self)
        self._replace_message(message)
        self._activate_current_view()
        self.application.invalidate()

    def set_message(self, message: str | None) -> None:
        """Show a persistent message until another action replaces it."""
        self._replace_message(message)
        self.application.invalidate()

    def set_transient_message(
        self,
        message: str,
        *,
        timeout: float = TRANSIENT_MESSAGE_SECONDS,
    ) -> None:
        """Show ``message`` briefly, then restore the current view's hint."""
        generation = self._replace_message(message)
        self.application.invalidate()

        async def expire() -> None:
            await asyncio.sleep(timeout)
            if generation != self._message_generation:
                return
            self.message = None
            self._message_task = None
            self._message_generation += 1
            if not self.application.is_done:
                self.application.invalidate()

        self._message_task = self.application.create_background_task(expire())

    def _replace_message(self, message: str | None) -> int:
        if self._message_task is not None:
            self._message_task.cancel()
            self._message_task = None
        self._message_generation += 1
        self.message = message
        return self._message_generation

    def set_outcome(self, message: str) -> None:
        """Record a factual final outcome and show it in the active footer."""
        self.final_message = message
        self.set_message(message)

    def suspend(
        self,
        func: Callable[[], Any],
        *,
        on_done: Callable[[], None] | None = None,
    ) -> None:
        """Temporarily hand the terminal to ``func``, then repaint this view."""
        if run_in_terminal is None:
            self.set_transient_message(
                "prompt_toolkit terminal handoff is unavailable"
            )
            return

        async def run() -> None:
            try:
                await run_in_terminal(func, in_executor=False)
            except OSError as exc:
                self.set_transient_message(
                    f"could not run external command: {exc}"
                )
            else:
                if on_done is not None:
                    on_done()
            self.application.invalidate()

        self.application.create_background_task(run())

    def run(self) -> MenuResult:
        try:
            result = self.application.run()
        except (KeyboardInterrupt, EOFError):
            return MenuResult("back", None)
        return result or MenuResult("back", None)

    def _dispatch(self, result: MenuResult) -> None:
        view = self.current_view
        assert isinstance(view, MenuView)
        view.on_result(self, result)
        if self.views and isinstance(self.current_view, MenuView):
            self.current_view.clamp_selection()
        if not self.application.is_done:
            self.application.invalidate()

    def _render_header(self) -> FormattedText:
        view = self.current_view
        status_callback = getattr(view, "status_text", None)
        status = status_callback() if status_callback is not None else ""
        summary = " · ".join(part for part in (status, view.summary) if part)
        right = getattr(view, "title_right", "")
        fragments: list[tuple[str, str]] = []
        gap = self._right_gap(view.title, right)
        if gap is None:
            fragments.append(("class:title", view.title + "\n"))
        else:
            fragments.append(("class:title", view.title))
            fragments.append(("class:summary", " " * gap + right + "\n"))
        fragments.append(("class:summary", summary + "\n"))
        fragments.append(("", "\n"))
        return FormattedText(fragments)

    def _right_gap(self, left: str, right: str) -> int | None:
        """Spaces before a right-aligned tail, or ``None`` to leave it off.

        ``None`` means there is no tail, or the terminal cannot hold both. The
        tail is the expendable half: it must never push what is on the left off
        the line.
        """
        if not right:
            return None
        columns = self.application.output.get_size().columns
        gap = columns - len(left) - len(right)
        return gap if gap >= 2 else None

    def _help_content(self) -> FormattedText:
        view = self.current_view
        exit_help = (
            "Exit the application (asks only for unsaved changes)"
            if self.exit_name is not None
            else None
        )
        columns = self.application.output.get_size().columns
        if isinstance(view, (TextInputView, MultilineInputView)):
            return _text_input_help(view, exit_help=exit_help, columns=columns)
        if isinstance(view, WorkspaceView):
            return _workspace_help(view, exit_help=exit_help, columns=columns)
        return _selector_help(
            view.actions,
            select_help=view.select_help,
            back_help=view.back_help,
            exit_help=exit_help,
            notes=view.help_notes,
            filtering=view.filter_rows is not None,
            columns=columns,
        )

    def _help_lines(self) -> list[list[tuple[str, str]]]:
        # The content ends in a newline, which leaves one empty last line.
        return list(split_lines(self._help_content()))[:-1]

    def _body_rows(self) -> int:
        # prompt_toolkit may draw taller than requested when there is room below.
        screen = self.application.renderer.last_rendered_screen
        height = screen.height if screen is not None else self.effective_height
        return max(height - self.HEADER_ROWS - self.FOOTER_ROWS, 1)

    def _help_scroll_limit(self) -> int:
        return max(len(self._help_lines()) - self._body_rows(), 0)

    def _render_help(self) -> FormattedText:
        # Clamped here too: a resize can shorten the scrollable range.
        offset = min(self.help_offset, self._help_scroll_limit())
        fragments = [("[SetCursorPosition]", "")]
        for line in self._help_lines()[offset:]:
            fragments.extend([*line, ("", "\n")])
        return FormattedText(fragments[:-1])

    def _render_body(self) -> FormattedText:
        view = self.current_view
        if self.help_visible:
            return self._render_help()
        assert isinstance(view, MenuView)
        rows = _render_menu_rows(
            view.rows,
            view.selected_index,
            empty_text=view.empty_text,
            columns=self.application.output.get_size().columns,
        )
        if not view.preamble:
            return rows
        return FormattedText(
            [("", view.preamble.rstrip("\n") + "\n\n"), *list(rows)]
        )

    def _render_input_prompt(self) -> FormattedText:
        view = self.current_view
        prompt = view.prompt if isinstance(view, TextInputView) else ""
        return FormattedText([("class:input.prompt", prompt)])

    def _render_footer(self) -> FormattedText:
        if self._exit_pending_concerns is not None:
            instruction = self._exit_prompt()
            style = "class:exit.prompt"
        elif self.help_visible:
            instruction = "C-g/Esc/b/q/Enter close help"
            if self._help_scroll_limit():
                instruction = f"↑↓/jk PgUp/PgDn scroll · {instruction}"
            style = "class:hint"
        else:
            instruction = self.message or self.current_view.instruction
            style = "class:hint"
            view = self.current_view
            if (
                self.message is None
                and isinstance(view, WorkspaceView)
                and view.editing_index == view.focused_index
            ):
                instruction = view.editing_instruction
            if callable(instruction):
                instruction = instruction()
            if (
                self.message is None
                and isinstance(view, WorkspaceView)
                and view.is_dirty is not None
                and view.is_dirty()
            ):
                instruction = f"{view.dirty_label} · {instruction}"
            if self.message is None and self.exit_name is not None:
                exit_hint = (
                    f"{instruction} · C-x exit" if instruction else "C-x exit"
                )
                if len(exit_hint) <= self.application.output.get_size().columns:
                    instruction = exit_hint
        return FormattedText([("", "\n"), (style, instruction)])

    def _active_body(self):
        view = self.current_view
        if self.help_visible:
            return self.body_window
        if isinstance(view, MenuView):
            return self.filtered_body if view.filter_rows is not None else self.body_window
        if isinstance(view, WorkspaceView):
            return view.container
        return self._input_area(view)

    def _input_changed(self, buffer) -> None:
        view = self.current_view
        if isinstance(view, (TextInputView, MultilineInputView)):
            view.text = buffer.text
            self._replace_message(None)

    def _filter_changed(self, buffer) -> None:
        view = self.current_view
        if isinstance(view, MenuView) and view.filter_rows is not None:
            view.filter_text = buffer.text
            view.rows = view.filter_rows(view.filter_text)
            view.selected_index = 0
            self._replace_message(None)

    def _input_area(self, view: TextInputView | MultilineInputView):
        if isinstance(view, MultilineInputView):
            return self.multiline_text_area
        return self.text_area

    def _load_input(self, view: TextInputView | MultilineInputView) -> None:
        self._input_area(view).buffer.set_document(
            Document(view.text, cursor_position=len(view.text)),
            bypass_readonly=True,
        )

    def _load_filter(self, view: MenuView) -> None:
        text = view.filter_text
        self.filter_area.buffer.set_document(Document(text, cursor_position=len(text)))

    def _activate_current_view(self) -> None:
        view = self.current_view
        if isinstance(view, (TextInputView, MultilineInputView)):
            self._load_input(view)
        elif isinstance(view, MenuView) and view.filter_rows is not None:
            self._load_filter(view)
        self._focus_current_view()

    def _focus_current_view(self) -> None:
        view = self.current_view
        if self.help_visible:
            self.application.layout.focus(self.body_control)
        elif isinstance(view, MenuView):
            target = self.filter_area if view.filter_rows is not None else self.body_control
            self.application.layout.focus(target)
        elif isinstance(view, WorkspaceView):
            view.clamp_focus()
            self.application.layout.focus(view.focus_target())
        else:
            self.application.layout.focus(self._input_area(view))

    def _before_render(self, application) -> None:
        if application.is_done:
            return
        rows = application.output.get_size().rows
        minimum_rows = self.MINIMUM_HEIGHT + self.RESERVED_TERMINAL_ROWS
        if rows < minimum_rows:
            self.error = (
                f"terminal has {rows} rows; at least {minimum_rows} are required"
            )
            application.erase_when_done = True
            application.exit(result=MenuResult("back", None))
            return
        view = self.current_view
        extra = (
            view.extra_height()
            if isinstance(view, WorkspaceView) and view.extra_height is not None
            else 0
        )
        self.effective_height = min(
            self.requested_height + extra,
            rows - self.RESERVED_TERMINAL_ROWS,
        )
        if self.on_poll is not None:
            self.on_poll(self)


def count_statuses(rows: list[MenuRow]) -> tuple[int, int, int]:
    todo = sum(1 for row in rows if row.status == "TODO")
    done = sum(1 for row in rows if row.status in TERMINAL_STATES)
    total = todo + done
    return todo, done, total


def print_task_dashboard(title: str, source: Path, rows: list[MenuRow]) -> None:
    todo, done, total = count_statuses(rows)
    print()
    print(f"ortask — reading {source}")
    print(f"Open: {todo}  Done: {done}  Total: {total}")
    if RICH_CONSOLE is not None and Table is not None:
        table = Table(title=title)
        table.add_column("#", justify="right")
        table.add_column("Status")
        table.add_column("Task")
        for row in rows:
            if row.status == "TODO":
                rendered_status = "[yellow]TODO[/]"
            elif row.status == "DONE":
                rendered_status = "[green]DONE[/]"
            else:
                rendered_status = f"[dim]{rich_escape(row.status)}[/]"
            text = rich_escape(row.text)
            if row.note:
                text += f" [dim]{rich_escape(row.note)}[/]"
            table.add_row(str(row.number), rendered_status, text)
        RICH_CONSOLE.print(table)
        if not rows:
            RICH_CONSOLE.print("[dim](no items)[/]")
        return

    print(title)
    print("  #  Status  Task")
    for row in rows:
        note = f" {row.note}" if row.note else ""
        print(f"  {row.number:>2}  {row.status:<6}  {row.text}{note}")
    if not rows:
        print("  (no items)")


def print_project_dashboard(
    title: str,
    source: str | Path,
    rows: list[ProjectRow],
    detail_header: str = "Location",
) -> None:
    print()
    print(f"Projects in {source}")
    if RICH_CONSOLE is not None and Table is not None:
        table = Table(title=title)
        table.add_column("#", justify="right")
        table.add_column("Project")
        table.add_column(detail_header)
        for row in rows:
            table.add_row(
                str(row.number), rich_escape(row.name), rich_escape(row.detail)
            )
        RICH_CONSOLE.print(table)
        if not rows:
            RICH_CONSOLE.print("[dim](no projects found)[/]")
        return

    print(title)
    print(f"  #  Project  {detail_header}")
    for row in rows:
        print(f"  {row.number:>2}  {row.name:<8}  {row.detail}")
    if not rows:
        print("  (no projects found)")
