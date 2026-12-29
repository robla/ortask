"""Interactive help scrolls and leads with save, undo, and redo (t0075)."""

import pytest

from ortasklib import menu, taskui

pytestmark = pytest.mark.skipif(
    menu.Application is None, reason="prompt_toolkit not installed"
)

FIRST = "Interactive help"
LAST = "While help is open"


def screens(view, keys, rows=24):
    """Press keys one at a time; return the help body rows after each."""
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.keys import Keys
    from prompt_toolkit.output import DummyOutput
    from prompt_toolkit.output.base import Size

    class Output(DummyOutput):
        def get_size(self):
            return Size(rows=rows, columns=80)

    seen = []
    with create_pipe_input() as pin:
        with create_app_session(input=pin, output=Output()):
            session = menu.InlineMenuSession(view, exit_name="orti")
            session._before_render(session.application)
            for key in keys:
                name = key if len(key) == 1 else Keys(key)
                active = [
                    binding
                    for binding in session.application.key_bindings.get_bindings_for_keys((name,))
                    if binding.filter()
                ]
                active[-1].handler(None)
                text = "".join(part[1] for part in session._render_body())
                seen.append(text.splitlines()[: session._body_rows()])
    return session, seen


def task_list():
    return menu.MenuView(
        rows=[menu.MenuRow(1, "TODO", "one"), menu.MenuRow(2, "TODO", "two")],
        on_result=lambda *_args: None,
        actions=taskui.TASK_MENU_ACTIONS,
    )


def test_save_undo_redo_are_visible_without_scrolling():
    _session, [first] = screens(task_list(), ["c-g"])
    assert FIRST in first[0]
    keys = [line.split()[0] for line in first if line.strip()]
    assert keys[keys.index("Enter") + 1:][:3] == ["C-s", "C-/", "C-r"]


@pytest.mark.parametrize("down, up", [("down", "up"), ("j", "k")])
def test_line_scrolling_stops_at_both_ends(down, up):
    session, seen = screens(task_list(), ["c-g", up, down, *[down] * 60, up])
    assert seen[1] == seen[0]
    assert seen[2][:-1] == seen[0][1:]
    assert LAST in seen[-2][-1]
    # Going past the end is not remembered: one step back moves at once.
    assert seen[-1][1:] == seen[-2][:-1]
    assert session.current_view.selected_index == 0


def test_page_keys_and_reopening_at_the_top():
    _session, seen = screens(
        task_list(), ["c-g", "pagedown", "pagedown", "pageup", "pageup", "pagedown", "c-g", "c-g"]
    )
    # This help is under two screens long, so one page lands on the end.
    assert LAST in seen[1][-1]
    assert seen[1][0] in seen[0]
    assert seen[2] == seen[1]
    assert seen[4] == seen[0]
    assert seen[-1] == seen[0]


def test_workspace_help_scrolls():
    from prompt_toolkit.layout import FormattedTextControl, Window

    control = FormattedTextControl("field", focusable=True)
    view = menu.WorkspaceView(
        Window(control), [control], lambda _session: None,
        help_entries=[(f"key{n}", "does something") for n in range(30)],
    )
    _session, seen = screens(view, ["c-g", *["pagedown"] * 4])
    assert LAST in seen[-1][-1]


def test_footer_offers_scrolling_only_when_needed():
    session, _seen = screens(task_list(), ["c-g"])
    assert "scroll" in "".join(part[1] for part in session._render_footer())
    session, _seen = screens(menu.TextInputView("", lambda *_args: None), ["c-g"])
    assert "scroll" not in "".join(part[1] for part in session._render_footer())


def test_scrolling_uses_the_height_actually_drawn(monkeypatch):
    # With room below, the application is drawn taller than it requested.
    from types import SimpleNamespace

    session, _seen = screens(task_list(), ["c-g"])
    requested = session._help_scroll_limit()
    renderer = SimpleNamespace(
        last_rendered_screen=SimpleNamespace(height=session.effective_height + 4)
    )
    monkeypatch.setattr(session.application, "renderer", renderer)
    assert session._help_scroll_limit() == requested - 4


def test_long_descriptions_wrap_under_the_description_column():
    session, _seen = screens(task_list(), ["c-g"])
    lines = ["".join(part[1] for part in line) for line in session._help_lines()]
    assert max(map(len, lines)) <= 80
    text = " ".join(" ".join(lines).split())
    assert "DONE+ (DONE, MOOT, SUPERSEDED)" in text
    assert "Title (title↑/↓)" in text
    index = next(n for n, line in enumerate(lines) if line.startswith("  C-t"))
    column = lines[index].index("Cycle")
    assert lines[index + 1][:column].isspace()
    assert not lines[index + 1][column].isspace()


def test_filter_and_sort_screen_shows_its_status_once():
    from ortasklib import viewui

    screen = viewui.view_options_screen(
        taskui.task_view(include_done=False), lambda *_args: None,
        title="Filter and sort: demo", save=lambda _session: None, save_help="Save",
    )
    session, _seen = screens(screen, [])
    for shown in ("TODO", "DONE+"):
        header = "".join(part[1] for part in session._render_header())
        assert header.count("Showing:") == 1
        assert f"Showing: {shown} · " in header
        screen.on_choice_change(session, 0, 1)
