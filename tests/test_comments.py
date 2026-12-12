"""Task comments (t0063)."""

import argparse
from datetime import datetime, timedelta, timezone

import pytest

from ortask_cmds import comment
from ortasklib import comments, conversation, manager, menu, taskui

SOURCE = "* Tasks\n** TODO t0001 Parent\nDesc\n*** TODO t0001.1 Child\n** TODO t0002 Next\n"
PST = timezone(timedelta(hours=-8))
WHEN = datetime(2026, 12, 11, 22, 20, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _pacific(pacific):
    pass


def text(lines):
    return "\n".join(lines) + "\n"


def test_first_comment_creates_section_before_subtasks():
    lines = comments.add_comment(SOURCE, "t0001", "Looks good", "RobLa", WHEN)
    assert lines == [
        "* Tasks",
        "** TODO t0001 Parent",
        "Desc",
        "*** Comments",
        "**** RobLa [2026-12-11 Fri 14:20]",
        ":PROPERTIES:",
        ":AUTHOR: RobLa",
        ":CREATED: [2026-12-11 Fri 14:20]",
        ":CREATED_TZ: -0800",
        ":END:",
        "Looks good",
        "*** TODO t0001.1 Child",
        "** TODO t0002 Next",
    ]


def test_comments_append_and_parse_in_order():
    once = text(comments.add_comment(SOURCE, "t0001", "One", "A", WHEN))
    twice = text(comments.add_comment(once, "t0001", "Two\nlines", "B", WHEN))
    notes = comments.task_comments(twice, "t0001")
    assert [(n.author, n.text) for n in notes] == [("A", ("One",)), ("B", ("Two", "lines"))]
    assert notes[0].created == "[2026-12-11 Fri 14:20]"
    assert comments.task_comments(twice, "t0001.1") == []
    # Comment headings are not tasks, and the subtask keeps its parent.
    assert "t0001.1" in twice and comments.task_comments(twice, "t0002") == []


@pytest.mark.parametrize("body", ["", "  \n", "* heading"])
def test_add_comment_rejects_empty_or_heading_text(body):
    with pytest.raises(ValueError):
        comments.add_comment(SOURCE, "t0001", body, "A", WHEN)


def test_cli_comment_writes_author(tmp_path, monkeypatch):
    path = tmp_path / "tasks.org"
    path.write_text(SOURCE)
    monkeypatch.setattr(comment, "default_reporter", lambda: "Tester")
    args = argparse.Namespace(file=path, id="t0001", text="Noted")
    assert comment.run_comment(args) == 0
    [note] = comments.task_comments(path.read_text(), "t0001")
    assert (note.author, note.text) == ("Tester", ("Noted",))


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def _press(control, key):
    """Run the Comments panel's own binding for one key."""
    from types import SimpleNamespace
    binding = next(b for b in control.content.key_bindings.bindings if b.keys == (key,) and b.filter())
    binding.handler(SimpleNamespace(key_sequence=[SimpleNamespace(key=key)]))


def _cursor(control):
    """The displayed row marked for the window cursor."""
    text = ""
    for style, fragment in control.content.text():
        if style == "[SetCursorPosition]":
            return text.count("\n")
        text += fragment
    return None


def _shown(control):
    return "".join(text for _style, text in control.content.text()).splitlines()


def test_orti_comments_unfold_in_place_fold_and_add(tmp_path, monkeypatch):
    # t0067: Comments is the workspace's last field; t0068: opening it reads
    # the whole task as one scrolling document.
    source = SOURCE.replace("Desc\n", ":PROPERTIES:\n:REPORTER: octocat\n:CREATED: [2026-12-11 Fri 14:20]\n:END:\n\n: Desc line\n")
    source = text(comments.add_comment(source, "t0001", "Imported", "hubot", WHEN,
                                       extra=(("SOURCE_ID", "9"),)))
    path = tmp_path / "tasks.org"
    path.write_text(source)
    monkeypatch.setattr(taskui, "default_reporter", lambda: "Tester")
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(
        manager.Project("demo", tmp_path, path), buf, include_done=True,
    )
    workspace = controller._focus_view(taskui.load_menu_items(buf)[0])
    assert workspace.focus_targets[5].text == "Desc line"  # Body without ": "
    panel = workspace.focus_targets[-1]
    index = len(workspace.focus_targets) - 1
    assert index in workspace.activate_focus_indices
    workspace.focused_index = index
    folded = _shown(panel)
    assert folded[-1] == "▶ ▸ Comments (1)  hubot"
    assert workspace.extra_height() == 0

    session = menu.InlineMenuSession(workspace)
    controller.session = session
    workspace.on_activate(session, index)
    assert workspace.editing_index is None
    shown = _shown(panel)
    # Opening inserts replies below the same heading without moving the cursor.
    assert shown[:6] == folded[:-1]
    assert shown[:2] == ["  Description:", "  Desc line"]
    assert shown[3:5] == ["  Subtasks", "  TODO    t0001.1 Child"]
    assert shown[6] == "▶ ▾ Comments (1)   + expand all · - collapse all"
    assert shown[8:10] == ["  ▾ hubot · 2026-12-11 14:20", "    Imported"]
    assert ("class:task.credit", shown[8].strip()) in panel.content.text()
    assert _cursor(panel) == 6

    _press(panel, "n")
    assert _cursor(panel) == 8
    _press(panel, " ")
    shown = _shown(panel)
    header = shown.index('▶ ▸ hubot · 2026-12-11 14:20 · "Imported"')
    assert shown[header - 2].startswith("  ── 1 comment: hubot")
    assert _cursor(panel) == header
    _press(panel, "+")
    assert "    Imported" in _shown(panel)
    _press(panel, "home")
    assert _cursor(panel) == 0

    workspace.focused_index = index
    _press(panel, "a")
    session.current_view.on_accept(session, "From orti")
    assert session.current_view is workspace
    shown = _shown(panel)
    added = next(i for i, line in enumerate(shown) if "▾ Tester · " in line)
    assert shown[added].endswith("(local, not posted)")
    assert _cursor(panel) == added
    assert path.read_text() == source

    # A folded thread fits on one page. Select and reopen only the second reply.
    _press(panel, "-")
    assert len(workspace.focus_targets) == index + 3
    workspace.focused_index = index
    _press(panel, "n")
    _press(panel, "n")
    assert any(line.startswith("▶ ▸ Tester") for line in _shown(panel))
    _press(panel, " ")
    assert "    From orti" in _shown(panel)
    assert "    Imported" not in _shown(panel)
    _press(panel, "p")
    assert any(line.startswith("▶ ▸ hubot") for line in _shown(panel))
    _press(panel, "p")
    _press(panel, " ")
    assert workspace.editing_index is None
    assert _shown(panel)[-1] == "▶ ▸ Comments (2)  hubot, Tester"


def test_orti_comments_add_through_keys_in_a_real_session(tmp_path, monkeypatch):
    # Tab past Body and Subtasks reaches Comments; Enter unfolds, a adds, q returns.
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    path = tmp_path / "tasks.org"
    path.write_text(text(comments.add_comment(SOURCE, "t0001", "Hi", "hubot", WHEN)))
    monkeypatch.setattr(taskui, "default_reporter", lambda: "Tester")
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(
        manager.Project("demo", tmp_path, path), buf, include_done=True,
    )
    with create_pipe_input() as pin, create_app_session(input=pin, output=DummyOutput()):
        pin.send_text("\r\t\t\t\r-afrom pipe\x13q\x18y")
        controller.run()
    notes = comments.task_comments(path.read_text(), "t0001")
    assert [(note.author, note.text) for note in notes] == [
        ("hubot", ("Hi",)), ("Tester", ("from pipe",)),
    ]


def test_folded_summary_counts_authors():
    notes = [comments.Comment(a, "", (), 0) for a in ["hubot", "octocat", "octocat"]]
    assert conversation.folded_summary(notes) == "3 comments: hubot, octocat (2)"


def test_body_hides_and_restores_fixed_width_prefixes():
    prose = ["", ": # Title", ":", ": text", ""]
    shown, frame = conversation.body_view(prose)
    assert shown == "# Title\n\ntext" and frame == (1, 1)
    assert conversation.body_prose(shown + "\nmore", frame) == "\n: # Title\n:\n: text\n: more\n"
    assert conversation.body_view(["plain", ": fixed"]) == ("plain\n: fixed", None)


def test_local_notes_are_their_own_section(tmp_path, capsys):
    # t0060.5: Local notes stay apart from the description and from comments.
    import ortask

    source = SOURCE.replace(
        "*** TODO t0001.1", "*** Local notes\nCall Dana first\n**** Sub-note\n*** TODO t0001.1"
    )
    lines = comments.add_comment(source, "t0001", "Noted", "A", WHEN)
    updated = text(lines)
    assert comments.local_notes(updated, "t0001") == ["Call Dana first", "**** Sub-note"]
    assert [n.text for n in comments.task_comments(updated, "t0001")] == [("Noted",)]
    assert comments.local_notes(updated, "t0002") == []
    path = tmp_path / "tasks.org"
    path.write_text(updated)
    assert ortask.cmd_show(argparse.Namespace(file=path, id="t0001")) == 0
    out = capsys.readouterr().out
    assert (
        "Comments (1)\n\n▾ A · 2026-12-11 14:20 (local, not posted)\n  Noted\n\n"
        "── Local notes "
    ) in out
    assert "\n  Call Dana first\n" in out


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_leaf_workspace_header_and_subtasks(tmp_path):
    # The credit stays pinned in both modes and a leaf needs only a summary count.
    source = SOURCE.replace("Next\n", "Next\n:PROPERTIES:\n:REPORTER: alex\n"
                            ":CREATED: [2026-12-11 Fri 14:20]\n:END:\n")
    path = tmp_path / "tasks.org"
    path.write_text(source)
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(
        manager.Project("demo", tmp_path, path), buf, include_done=True,
    )
    workspace = controller._focus_view(taskui.load_menu_items(buf)[-1])
    assert "Subtasks: 0" in workspace.summary
    title, credit = workspace.container.children[1:3]
    panel = workspace.focus_targets[-1]
    workspace.focused_index = len(workspace.focus_targets) - 1
    controller.session = menu.InlineMenuSession(workspace)
    for _ in range(2):
        _press(panel, " ")
        assert _shown(title.children[0])[0].endswith("Title: ")
        assert title.children[1] is workspace.focus_targets[4].window
        assert credit.filter()
        assert _shown(credit.content) == ["  Reported by alex · 2026-12-11 14:20"]
        assert not any("Subtasks" in line for line in _shown(panel))
    assert path.read_text() == source


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_oversized_comment_scrolls_without_selecting_prose(tmp_path):
    # Scroll through one tall reply in either direction before leaving its target.
    from prompt_toolkit.application.current import set_app
    from prompt_toolkit.layout.mouse_handlers import MouseHandlers
    from prompt_toolkit.layout.screen import Screen, WritePosition

    path = tmp_path / "tasks.org"
    source = SOURCE
    for author, body in [("alex", "Line\n" * 10), ("sam", "Reply")]:
        source = text(comments.add_comment(source, "t0001", body, author, WHEN))
    path.write_text(source)
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(
        manager.Project("demo", tmp_path, path), buf, include_done=True,
    )
    workspace = controller._focus_view(taskui.load_menu_items(buf)[0])
    workspace.focused_index = len(workspace.focus_targets) - 1
    panel = workspace.focus_targets[-1]

    controller.session = menu.InlineMenuSession(workspace)
    app = controller.session.application
    _press(panel, " ")
    _press(panel, "n")

    def draw():
        with set_app(app):
            app.render_counter += 1
            panel.write_to_screen(Screen(), MouseHandlers(), WritePosition(0, 0, 103, 5),
                                  "", True, None)
        return panel.vertical_scroll

    draw()
    first = draw()
    target = workspace.focused_index
    assert workspace.scroll_field(1)
    assert draw() == first + 1
    _press(panel, "pagedown")
    assert draw() == first + 5
    assert workspace.focused_index == target
    assert workspace.scroll_field(1)
    draw()
    assert not workspace.scroll_field(1)
    assert workspace.scroll_field(-1)
    draw()
    assert workspace.focused_index == target
    _press(panel, " ")
    assert any(line.startswith("▶ ▸ alex") for line in _shown(panel))
    assert not workspace.scroll_field(1)
    _press(panel, "end")
    assert draw() == len(_shown(panel)) - 5
    _press(panel, "home")
    assert draw() == 0
    assert path.read_text() == source


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_workspace_drafts_and_folds_survive_space_toggle(tmp_path):
    # Opening and closing Comments keeps both drafts, the heading row and reply folds.
    path = tmp_path / "tasks.org"
    source = text(comments.add_comment(SOURCE, "t0001", "Reply", "alex", WHEN))
    path.write_text(source)
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(
        manager.Project("demo", tmp_path, path), buf, include_done=True,
    )
    workspace = controller._focus_view(taskui.load_menu_items(buf)[0])
    controller.session = menu.InlineMenuSession(workspace)
    title, body = workspace.focus_targets[4:6]
    title.text = "Draft title"
    body.text = "Draft description\nSecond line"
    workspace.focused_index = len(workspace.focus_targets) - 1
    panel = workspace.focus_target()
    heading = _cursor(panel)
    before = _shown(panel)[:heading]
    assert before[:3] == ["  Description:", "  Draft description", "  Second line"]
    _press(panel, " ")
    assert _cursor(panel) == heading
    assert _shown(panel)[:heading] == before
    _press(panel, "n")
    _press(panel, " ")
    _press(panel, "p")
    _press(panel, " ")
    assert workspace.focus_target() is panel
    assert _cursor(panel) == heading
    _press(panel, " ")
    assert any(line.startswith("  ▸ alex") for line in _shown(panel))
    _press(panel, " ")
    assert workspace.editing_index is None
    assert _shown(panel)[:heading] == before
    assert title.text == "Draft title"
    assert workspace.is_dirty()
    assert path.read_text() == source


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_workspace_navigation_through_replies_and_description(tmp_path):
    # Actual arrow and Tab bindings traverse whole replies and return to an editable description.
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    path = tmp_path / "tasks.org"
    source = SOURCE
    for author in ("alex", "sam"):
        source = text(comments.add_comment(source, "t0001", "One\nTwo", author, WHEN))
    path.write_text(source)
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(
        manager.Project("demo", tmp_path, path), buf, include_done=True,
    )
    view = controller._focus_view(taskui.load_menu_items(buf)[0])
    with create_pipe_input() as pin, create_app_session(input=pin, output=DummyOutput()):
        session = menu.InlineMenuSession(view)
        controller.session = session
        visited = []

        def record(_processor):
            visited.append((view.focused_index, view.editing_index, view.instruction()))

        session.application.key_processor.after_key_press += record
        pin.send_text("\t\t\t\r\x1b[B\t\x1b[A\x1b[Z\x1b[A\x1b[A\r\x1b\x1b")
        session.run()
    assert [i for i, _, _ in visited[:10]] == [5, 6, 7, 7, 8, 9, 8, 7, 6, 5]
    assert all(editing is None for _, editing, _ in visited[:10])
    assert "Enter edit description" in visited[0][2]
    assert "Space collapse comment 1/2" in visited[4][2]
    assert visited[10][:2] == (5, 5)
    assert path.read_text() == source
