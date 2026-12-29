"""Tasks stay listed in orti after a state change (t0074)."""

import pytest

from ortasklib import menu
from test_task_creation import Session, controller_for

TEXT = "* Tasks\n** TODO t0001 One\n** TODO t0002 Two\n** DONE t0003 Three\n"


def listed(session):
    return [(row.status, row.text.split()[0]) for row in session.current_view.rows]


def press(session, action):
    view = session.current_view
    view.on_result(session, menu.MenuResult(action, view.selected_index))


def test_toggled_task_stays_highlighted_and_toggles_back(tmp_path):
    # The second press must reverse the first, not change the next task.
    controller, buf = controller_for(tmp_path / "tasks.org", TEXT)
    session = Session(controller.initial_view())
    press(session, "toggle")
    assert listed(session) == [("DONE", "t0001"), ("TODO", "t0002")]
    assert session.current_view.selected_index == 0
    assert session.current_view.summary == "Open: 1  Done: 1  Total: 2"
    assert session.message == "t0001 → DONE (unsaved) · C-/ undo"
    press(session, "toggle")
    assert buf.read() == TEXT
    assert session.message == "t0001 → TODO · C-/ undo"


@pytest.mark.parametrize("action", ["save", "sort", "undo"])
def test_other_actions_do_not_refilter(tmp_path, action):
    controller, _buf = controller_for(tmp_path / "tasks.org", TEXT)
    session = Session(controller.initial_view())
    session.set_outcome = session.set_transient_message
    press(session, "toggle")
    press(session, action)
    assert [ref for _, ref in listed(session)] == ["t0001", "t0002"]


def test_cycling_the_filter_drops_the_task(tmp_path):
    controller, _buf = controller_for(tmp_path / "tasks.org", TEXT)
    session = Session(controller.initial_view())
    press(session, "toggle")
    for _ in range(3):
        press(session, "filter")
    assert controller.filter_mode == "todo"
    assert listed(session) == [("TODO", "t0002")]


def test_view_screen_round_trip_drops_the_task(tmp_path):
    # The list is not redrawn between choices, so the change itself must count.
    controller, _buf = controller_for(tmp_path / "tasks.org", TEXT)
    session = Session(controller.initial_view())
    press(session, "toggle")
    task_list = session.current_view
    press(session, "view")
    for _ in range(3):
        session.current_view.on_choice_change(session, 0, 1)
    assert controller.filter_mode == "todo"
    session.current_view = task_list
    task_list.on_resume(session)
    assert listed(session) == [("TODO", "t0002")]


def test_task_without_an_id_stays_listed(tmp_path):
    # The first edit assigns an ID, so the row's reference changes under it.
    controller, _buf = controller_for(
        tmp_path / "tasks.org", "* Tasks\n** TODO Plain\n** TODO t0002 Two\n"
    )
    session = Session(controller.initial_view())
    press(session, "toggle")
    assert [status for status, _ in listed(session)] == ["DONE", "TODO"]
    assert session.current_view.selected_index == 0
    assert session.message.startswith("tb-")


def test_subtask_stays_under_its_expanded_parent(tmp_path):
    controller, _buf = controller_for(
        tmp_path / "tasks.org", "* Tasks\n** TODO t0001 One\n*** TODO t0001.1 Child\n"
    )
    session = Session(controller.initial_view())
    press(session, "fold")
    session.current_view.selected_index = 1
    press(session, "toggle")
    assert [status for status, _ in listed(session)] == ["TODO", "DONE"]
    assert session.current_view.selected_index == 1
