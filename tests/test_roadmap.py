from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ortasklib import dependencies, manager, menu, taskui


def heading(
    ref: str, blockers: str = "", *, level: int = 2,
    state: str = "TODO", tags: str = "",
) -> str:
    return (
        f"{'*' * level} {state} {ref} Task {ref}{tags}\n"
        f":PROPERTIES:\n:ID: {ref}\n"
        + (f":BLOCKER: ids({blockers})\n" if blockers else "")
        + ":END:\n"
    )


def test_roadmap_orders_the_task_example_and_lists_shared_links_once() -> None:
    # Ordered blockers produce the task's example and retain all immediate reasons.
    original = "* Tasks\n" + "".join(
        heading(ref, blockers) for ref, blockers in (
            ("t0001", "t0002 t0003 t0004 t0005"), ("t0002", ""),
            ("t0003", "t0006 t0007 t0008"), ("t0004", "t0006"), ("t0005", ""),
            ("t0006", ""), ("t0007", ""), ("t0008", "t0009 t0010"),
            ("t0009", ""), ("t0010", ""),
        )
    )
    report = dependencies.trace_roadmap(original, ("1",))
    assert report.complete
    assert [step.ref for step in report.steps] == [
        f"t{i:04d}" for i in (2, 6, 7, 9, 10, 8, 3, 4, 5, 1)
    ]
    assert report.steps[1].needed_by == ("t0003", "t0004")
    assert report.steps[-1].goal


def test_roadmap_uses_subtask_edges_at_each_level_and_prunes_finished_branches() -> None:
    # A peer prerequisite's descendants are work too, including those under groups.
    original = (
        "#+TODO: TODO | DONE MOOT\n* Tasks\n"
        + heading("t0001", "t0002 t0003")
        + heading("t0002")
        + "*** Group\n"
        + heading("t0002.1", level=4)
        + heading("t0002.1.1", level=5)
        + heading("t0003", "external", state="MOOT")
    )
    report = dependencies.trace_roadmap(original, ("t0001",))
    assert report.complete and report.omitted_finished == 1
    assert [step.ref for step in report.steps] == ["t0002.1.1", "t0002.1", "t0002", "t0001"]
    assert report.steps[0].needed_by == ("t0002.1",)
    report = dependencies.trace_roadmap(original, ("t0001",), include_done=True)
    assert not report.complete and report.omitted_finished == 0
    assert [step.ref for step in report.steps][-3:] == ["external", "t0003", "t0001"]
    assert report.steps[-3].unresolved


def test_project_roadmap_uses_only_direct_open_goal_tags_and_orders_goals() -> None:
    # Dependency order takes precedence over priority, then numeric task ID.
    original = (
        "* Tasks\n"
        + heading("t0010", tags=" :goal:")
        + heading("t0003", "t0010", tags=" :goal:")
        + heading("t0003.1", level=3)
        + heading("t0002", state="DONE", tags=" :goal:")
        + heading("t0011", tags=" :other:")
        + heading("t0001", tags=" :goal:extra:").replace("TODO t0001", "TODO [#A] t0001")
    )
    report = dependencies.trace_roadmap(original)
    assert report.goals == ("t0001", "t0003", "t0010")
    assert [step.ref for step in report.steps] == ["t0001", "t0010", "t0003.1", "t0003"]
    assert not report.steps[2].goal
    assert report.not_on_roadmap == 1
    explicit = dependencies.trace_roadmap(original, ("t0003", "t0001"))
    assert explicit.goals == ("t0003", "t0001") and explicit.not_on_roadmap is None


def test_roadmap_reports_cycles_and_missing_ids_as_incomplete() -> None:
    # Structural and explicit edges can form a cycle without losing the usable steps.
    original = (
        "* Tasks\n"
        + heading("t0001", "outside")
        + heading("t0001.1", "t0001 outside", level=3)
    )
    report = dependencies.trace_roadmap(original, ("t0001",))
    assert not report.complete
    assert "Dependency cycle: t0001 → t0001.1 → t0001" in report.warnings
    assert any("missing or outside this file" in warning for warning in report.warnings)
    assert [step.ref for step in report.steps] == ["outside", "t0001.1", "t0001"]
    assert report.steps[0].needed_by == ("t0001", "t0001.1")


def test_roadmap_cli_json_returns_partial_data_and_does_not_write(tmp_path: Path) -> None:
    # Incomplete graphs emit valid JSON and a distinct status for shell callers.
    path = tmp_path / "tasks.org"
    original = "* Tasks\n" + heading("t0001", "missing", tags=" :goal:")
    path.write_text(original)
    command = [sys.executable, str(ROOT / "ortask.py"), "--file", str(path), "roadmap"]
    result = subprocess.run(command + ["--format", "json"], text=True, capture_output=True)
    data = json.loads(result.stdout)
    assert result.returncode == 2
    assert data["complete"] is False and data["steps"][0]["unresolved"]
    assert data["goals"] == ["t0001"]
    result = subprocess.run(command + ["does-not-exist"], text=True, capture_output=True)
    assert result.returncode == 1 and "not found" in result.stderr
    assert path.read_text() == original


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_orti_roadmap_opens_a_step_and_returns_to_dependencies(tmp_path: Path, monkeypatch) -> None:
    # The real r binding opens the same plan, and Enter navigates into a step.
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    path = tmp_path / "tasks.org"
    original = "* Tasks\n" + heading("t0001", "t0002") + heading("t0002")
    path.write_text(original)
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(
        manager.Project("demo", tmp_path, path), buf, include_done=True,
    )
    workspace = controller._focus_view(taskui.load_menu_items(buf)[0])
    with create_pipe_input() as pin, create_app_session(input=pin, output=DummyOutput()):
        session = menu.InlineMenuSession(
            workspace, action_keys=controller.action_keys(), exit_name="orti",
        )
        push = session.push_view
        seen = []

        def record(view) -> None:
            seen.append(view)
            push(view)

        monkeypatch.setattr(session, "push_view", record)
        pin.send_text("\x1b[Z\x1b[Z\x1b[Z\rr\r\x1b\x1b\x18")
        session.run()

    assert [view.title for view in seen] == ["Dependencies: t0001", "Roadmap: t0001", "Edit t0002"]
    assert "needed by t0001" in seen[1].rows[0].text
    assert session.current_view is seen[0]
    assert path.read_text() == original
