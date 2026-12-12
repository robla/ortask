"""Buffered task creation contracts."""

import pytest

from ortasklib import core, manager, menu, taskui, tasks


class Session:
    def __init__(self, view):
        self.current_view = view
        self.message = ""

    def push_view(self, view):
        self.current_view = view

    def pop_view(self):
        pass

    def replace_view(self, view):
        self.current_view = view

    def set_transient_message(self, message):
        self.message = message


def controller_for(path, text, filter_mode="todo"):
    path.write_text(text)
    buf = taskui.OrgBuffer(path)
    project = manager.Project("demo", path.parent, path)
    controller = taskui.InteractiveTaskController(project, buf, True, filter_mode=filter_mode)
    return controller, buf


def test_add_stages_preserves_source_and_reserves_archived_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(taskui, "default_reporter", lambda: None)
    # Creation includes prior drafts, preserves adjacent prose, and is one undo step.
    original = "Introduction\n* Tasks\n** TODO t0001 Original\nBody\n* Notes\nKeep me\n"
    path = tmp_path / "tasks.org"
    controller, buf = controller_for(path, original)
    path.with_name("tasks.org_archive").write_text("* DONE t0009 Retired\n")
    buf.apply(tasks.change_text(buf.read(), "t0001", "Draft"))
    before = buf.read()
    session = Session(controller.initial_view())
    session.current_view.on_result(session, menu.MenuResult("add", 0))
    assert isinstance(session.current_view, menu.TextInputView)
    session.current_view.on_accept(session, " New task ")
    assert buf.read() == before.replace("* Notes\n", "** TODO t0010 New task\n* Notes\n")
    assert path.read_text() == original
    assert "t0010" in session.current_view.rows[session.current_view.selected_index].text
    buf.undo()
    assert buf.read() == before
    buf.redo()
    added = buf.read()
    path.write_text(original + "External prose\n")
    with pytest.raises(taskui.BufferChangedError):
        buf.save()
    assert buf.read() == added
    assert path.read_text().endswith("External prose\n")


@pytest.mark.parametrize("text", ["", "* Tasks\n"])
def test_add_empty_list_and_done_filter(tmp_path, text):
    # Empty lists can add, and DONE-only views reveal the new open task.
    controller, buf = controller_for(tmp_path / "tasks.org", text, "done")
    session = Session(controller.initial_view())
    session.current_view.on_result(session, menu.MenuResult("add", None))
    session.current_view.on_accept(session, "First")
    assert controller.filter_mode == "todo"
    assert core.parse_org(buf.read())[0].text == "First"
    assert "showing open tasks" in session.message
    buf.save()
    assert buf.path.read_text() == buf.read()


@pytest.mark.parametrize("title", ["", "   ", "one\ntwo", "one\rtwo", "one\n"])
def test_add_rejects_invalid_title_without_edit(tmp_path, title):
    # Invalid submissions stay in the prompt without creating an undo entry.
    controller, buf = controller_for(tmp_path / "tasks.org", "* Tasks\n")
    prompt = controller._add_task_view()
    session = Session(prompt)
    prompt.on_accept(session, title)
    assert session.current_view is prompt
    assert not buf.dirty
    assert not buf.can_undo


def test_add_refuses_arbitrary_org_bootstrap(tmp_path):
    # Creation must not silently turn prose into a task file.
    controller, buf = controller_for(tmp_path / "notes.org", "* Notes\nProse\n")
    session = Session(controller.initial_view())
    controller._add_task_view().on_accept(session, "New")
    assert not buf.dirty
    assert "add one explicitly" in session.message


def test_add_cancel_keeps_buffer_untouched(tmp_path):
    # Opening a title prompt allocates nothing and stages nothing.
    controller, buf = controller_for(tmp_path / "tasks.org", "* Tasks\n")
    session = Session(controller.initial_view())
    session.current_view.on_result(session, menu.MenuResult("add", None))
    assert isinstance(session.current_view, menu.TextInputView)
    assert not buf.dirty
    assert not buf.can_undo


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_add_keyboard_cancel_then_create_and_save(tmp_path):
    # The real key route cancels a draft, accepts shortcut letters as text, and saves.
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    controller, buf = controller_for(tmp_path / "tasks.org", "* Tasks\n")
    with create_pipe_input() as pin:
        with create_app_session(input=pin, output=DummyOutput()):
            pin.send_text("aCancelled\x1baActual task\r\x13\x18")
            controller.run()
    assert [item.text for item in core.parse_org(buf.path.read_text())] == ["Actual task"]
    assert not buf.dirty
