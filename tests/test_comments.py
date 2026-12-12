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
def test_orti_comments_view_reads_folds_and_adds(tmp_path, monkeypatch):
    # t0066: the Comments control opens a linear, foldable reader of the task.
    source = SOURCE.replace("Desc\n", ":PROPERTIES:\n:REPORTER: octocat\n:END:\n\n: Desc line\n")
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
    assert workspace.summary.startswith("Reported by octocat · Tags: none")
    assert workspace.focus_targets[6].text == "Desc line"  # Body without ": "
    session = menu.InlineMenuSession(workspace)
    workspace.on_activate(session, 4)
    view = session.current_view
    assert view.title == "Comments: t0001" and view.plain
    shown = [row.text for row in view.rows]
    assert "Desc line" in shown and "▾ hubot · 2026-12-11 14:20" in shown
    assert not any(line.startswith(": ") for line in shown)
    assert view.summary == "1 comment: hubot"

    view.on_result(session, menu.MenuResult("next", view.selected_index))
    assert view.rows[view.selected_index].text == "▾ hubot · 2026-12-11 14:20"
    view.on_result(session, menu.MenuResult("select", view.selected_index))
    assert view.rows[view.selected_index].text == '▸ hubot · 2026-12-11 14:20 · "Imported"'
    assert any(row.text.startswith("── 1 comment: hubot") for row in view.rows)

    view.on_result(session, menu.MenuResult("add", None))
    session.current_view.on_accept(session, "From orti")
    assert session.current_view is view
    assert view.rows[view.selected_index].text.startswith("▾ Tester · ")
    assert view.rows[view.selected_index].text.endswith("(local, not posted)")
    assert path.read_text() == source
    assert view.summary == "2 comments: hubot, Tester"


def test_folded_summary_counts_authors():
    notes = [comments.Comment(a, "", (), 0) for a in ["hubot", "octocat", "octocat"]]
    assert conversation.folded_summary(notes) == "3 comments: hubot, octocat (2)"
    assert conversation.initially_folded(notes) == set()
    assert conversation.initially_folded(notes * 2) == {0, 1, 2}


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
        "Comments:\n  A · 2026-12-11 14:20 (local, not posted)\n    Noted\n"
        "Local notes:\n  Call Dana first\n"
    ) in out
