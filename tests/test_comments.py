"""Task comments (t0063)."""

import argparse
from datetime import datetime, timedelta, timezone

import pytest

from ortask_cmds import comment
from ortasklib import comments, manager, menu, taskui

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
def test_orti_comments_view_adds_unsaved_comment(tmp_path, monkeypatch):
    path = tmp_path / "tasks.org"
    path.write_text(SOURCE)
    monkeypatch.setattr(taskui, "default_reporter", lambda: "Tester")
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(
        manager.Project("demo", tmp_path, path), buf, include_done=True,
    )
    workspace = controller._focus_view(taskui.load_menu_items(buf)[0])
    session = menu.InlineMenuSession(workspace)
    workspace.on_activate(session, len(workspace.focus_targets) - 1)
    view = session.current_view
    assert view.title == "Comments: t0001" and view.rows == []
    view.on_result(session, menu.MenuResult("add", None))
    session.current_view.on_accept(session, "From orti")
    assert session.current_view is view
    assert [row.text for row in view.rows] and view.rows[0].note == "From orti"
    assert path.read_text() == SOURCE
    assert comments.task_comments(buf.read(), "t0001")[0].author == "Tester"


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
    assert "Comments:\n  A [2026-12-11 Fri 14:20]\n    Noted\nLocal notes:\n  Call Dana first\n" in out
