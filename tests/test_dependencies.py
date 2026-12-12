from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import orglib
import ortask
from ortasklib import dependencies


def fixture_text(blocker: str = "ids(proj-a)", state: str = "TODO") -> str:
    return (
        "#+TODO: TODO | DONE MOOT\n* Tasks\n"
        f"** {state} t0001 First\n:PROPERTIES:\n:ID: proj-a\n:END:\n"
        f"** TODO t0002 Second\n:PROPERTIES:\n:BLOCKER: {blocker}\n:END:\n"
    )


def test_outline_retains_spans_ancestors_planning_and_drawer_values() -> None:
    # Parsing is lossless, with local properties and exact CRLF/Unicode spans.
    text = (
        "* Tasks\r\n** TODO t0001 Café\r\nDEADLINE: <2026-10-30 Fri>\r\n"
        ":PROPERTIES:\r\n:ID: one\r\n:ID: two\r\n:END:\r\n"
        "#+begin_example\r\n*** TODO t9999 Fake\r\n#+end_example\r\n"
        "*** TODO t0001.1 Child\r\nBody\r\n"
    )
    doc = orglib.parse(text)
    entries = doc.outline()
    # t0008: as in Org, a column-0 heading inside a block is a heading.
    assert len(entries) == 4
    assert entries[2].title == "TODO t9999 Fake"
    assert entries[3].ancestors == (0, 1)
    assert entries[3].properties == ()
    parent = entries[1]
    assert parent.property_values("id") == ("one", "two")
    assert text[parent.heading_span.start:parent.heading_span.end] == "** TODO t0001 Café\r\n"
    assert parent.drawer_span is not None
    assert text[parent.drawer_span.start:parent.drawer_span.end] == (
        ":PROPERTIES:\r\n:ID: one\r\n:ID: two\r\n:END:\r\n"
    )
    assert text[parent.span.start:parent.span.end].endswith("Body\r\n")
    # An escaped ",*" line in a block is not a heading.
    escaped = "* Tasks\n** TODO t0001 A\n#+begin_src org\n,** TODO t9999 Escaped\n#+end_src\n"
    assert [e.title for e in orglib.parse(escaped).outline()] == ["Tasks", "TODO t0001 A"]
    assert [t.id for t in orglib.parse(escaped).tasks()] == ["t0001"]
    assert doc.render() == text


@pytest.mark.parametrize("blocker", ["ids(proj-a)", "ids(proj-a) !done?"])
@pytest.mark.parametrize("state,expected", [("TODO", "blocked"), ("DONE", "ready"), ("MOOT", "ready")])
def test_explicit_forms_and_terminal_states(blocker: str, state: str, expected: str) -> None:
    # Edna ids() resolves Org IDs and uses the declared done states.
    report = dependencies.inspect_dependencies(fixture_text(blocker, state))
    assert report.results[2].status == expected
    assert report.results[2].prerequisites == (1,)
    assert report.results[1].dependents == (2,)


@pytest.mark.parametrize("blocker,reason", [
    ("ids(t0001)", "missing or outside"),
    ("ids(missing)", "missing or outside"),
    ("proj-a", "unsupported BLOCKER"),  # org-depend's plain list
    ("previous-sibling", "unsupported BLOCKER"),
    ("ids(other.org#proj-a)", "unsupported BLOCKER"),
    ("ids(proj-a) done?", "unsupported BLOCKER"),
    ("(progn (danger))", "unsupported BLOCKER"),
    ("", "unsupported BLOCKER"),
])
def test_unknown_and_unsupported_blockers(blocker: str, reason: str) -> None:
    # Heading IDs are not Org IDs; unsupported expressions stay unevaluated.
    report = dependencies.inspect_dependencies(fixture_text(blocker))
    assert report.results[2].status == "unevaluated"
    assert any(reason in value for value in report.results[2].reasons)


def test_ordered_predecessors_under_a_grouping_heading() -> None:
    # ORDERED follows the actual outline, including non-task grouping headings.
    text = (
        "* Tasks\n** Group\n:PROPERTIES:\n:ORDERED: t\n:END:\n"
        "*** TODO t0001 First\n*** TODO t0002 Second\n"
    )
    report = dependencies.inspect_dependencies(text)
    assert report.results[3].ordered_predecessors == (2,)
    assert report.results[3].status == "ready"  # structural blocking is off
    assert report.results[2].ordered_predecessors == ()


def test_structure_defaults_to_information_and_honors_noblocking() -> None:
    # Structural edges require explicit opt-in; NOBLOCKING exempts an entry.
    text = "* Tasks\n** TODO t0001 Parent\n*** TODO t0001.1 Child\n"
    report = dependencies.inspect_dependencies(text)
    assert report.results[1].status == "ready"
    assert report.results[1].open_subtasks == (2,)
    assert dependencies.inspect_dependencies(text, structural=True).results[1].status == "blocked"
    exempt = text.replace("Parent\n", "Parent\n:PROPERTIES:\n:NOBLOCKING: t\n:END:\n")
    assert dependencies.inspect_dependencies(exempt, structural=True).results[1].status == "ready"


@pytest.mark.parametrize("suffix", [
    "** TODO t0003 Duplicate\n:PROPERTIES:\n:ID: proj-a\n:END:\n",
    "",
])
def test_duplicate_and_self_referential_ids(suffix: str) -> None:
    # Duplicate Org IDs and self-links never produce ready status.
    text = fixture_text() + suffix
    if not suffix:
        text = text.replace(":BLOCKER: ids(proj-a)", ":ID: second\n:BLOCKER: ids(second)")
    result = dependencies.inspect_dependencies(text).results[2]
    assert result.status == "unevaluated"
    assert any(("duplicate" if suffix else "cycle") in r for r in result.reasons)


def test_cycles_even_when_targets_done_and_upstream_references() -> None:
    # A reachable cycle is reported even when all cyclic prerequisites are done.
    text = fixture_text(state="DONE").replace(
        ":ID: proj-a", ":ID: proj-a\n:BLOCKER: ids(second)"
    ).replace(":BLOCKER: ids(proj-a)", ":ID: second\n:BLOCKER: ids(proj-a)")
    text += "** TODO t0003 Third\n:PROPERTIES:\n:BLOCKER: ids(second)\n:END:\n"
    report = dependencies.inspect_dependencies(text)
    assert all(r.status == "unevaluated" for r in report.results[1:])


@pytest.mark.parametrize("drawer", [
    ":PROPERTIES:\n:BLOCKER: ids(proj-a)\n",
    ":PROPERTIES:\nbad line\n:END:\n",
    "prose\n:PROPERTIES:\n:BLOCKER: ids(proj-a)\n:END:\n",
    ":PROPERTIES:\n:BLOCKER: ids(proj-a)\n:BLOCKER: proj-a\n:END:\n",
    ":PROPERTIES:\n:ID: second\n:END:\n:PROPERTIES:\n:BLOCKER: ids(proj-a)\n:END:\n",
])
def test_malformed_drawers_are_not_silently_ready(drawer: str) -> None:
    # Partial or ambiguous metadata remains visible as unevaluated.
    text = fixture_text().split("** TODO t0002")[0] + "** TODO t0002 Second\n" + drawer
    assert dependencies.inspect_dependencies(text).results[2].status == "unevaluated"


def test_keyword_defaults_annotations_custom_states_and_setupfile() -> None:
    # Completion follows file declarations, never ortask's global terminal set.
    text = fixture_text(state="MOOT")
    assert dependencies.inspect_dependencies(text.split("\n", 1)[1]).results[2].status == "unevaluated"
    custom = text.replace("TODO | DONE MOOT", "TODO(t) | DONE(d!) CANCELED(c@)").replace(
        "** MOOT", "** CANCELED"
    )
    assert dependencies.inspect_dependencies(custom).results[2].status == "ready"
    assert dependencies.inspect_dependencies("#+SETUPFILE: hidden.org\n" + text).results[2].status == "unevaluated"
    assert dependencies.inspect_dependencies(text.replace("TODO | DONE MOOT", "TODO MOOT | DONE MOOT")).results[2].status == "unevaluated"


def test_file_wide_targets_and_edna_literal_ids() -> None:
    # Targets outside Tasks resolve; Edna ids() names literal IDs, not finders.
    text = (
        "* DONE External heading\n:PROPERTIES:\n:ID: previous-sibling\n:END:\n"
        "* Tasks\n** TODO t0001 Work\n"
        ":PROPERTIES:\n:BLOCKER: ids(previous-sibling) !done?\n:END:\n"
    )
    report = dependencies.inspect_dependencies(text)
    assert report.results[2].prerequisites == (0,)
    assert report.results[2].status == "ready"


def test_multiple_blockers_keep_unknown_reason_over_blocked() -> None:
    # An unresolved reference remains unevaluated even alongside a known blocker.
    report = dependencies.inspect_dependencies(fixture_text("ids(proj-a unknown)"))
    result = report.results[2]
    assert result.status == "unevaluated"
    assert any("unfinished prerequisite" in r for r in result.reasons)
    assert any("missing or outside" in r for r in result.reasons)


def test_show_outputs_both_directions_and_preserves_source(tmp_path: Path, capsys) -> None:
    # The CLI appends dependency details, resolves shorthand, and never writes.
    path = tmp_path / "tasks.org"
    text = fixture_text().replace("t0002", "tw26W24")
    path.write_text(text)
    original = path.read_bytes()
    assert ortask.cmd_show(argparse.Namespace(file=path, id="26W24")) == 0
    out = capsys.readouterr().out
    assert "Dependencies: blocked" in out
    assert "Prerequisites:\n    TODO t0001 First" in out
    assert ortask.cmd_show(argparse.Namespace(file=path, id="26W24", org=True)) == 0
    out = capsys.readouterr().out
    assert ":BLOCKER: ids(proj-a)" in out and "Dependencies" not in out
    assert ortask.cmd_show(argparse.Namespace(file=path, id="t0001")) == 0
    assert "Dependents:\n    TODO tw26W24 Second" in capsys.readouterr().out
    assert path.read_bytes() == original


def test_dependencies_by_line_links_tasks_and_non_task_headings() -> None:
    # t0056.2: the UI summary keys by heading line and marks what can open.
    text = (
        "#+TODO: TODO | DONE MOOT\n"
        "* Reference\n:PROPERTIES:\n:ID: ref\n:END:\n"
        "* Tasks\n"
        "** TODO t0001 First\n:PROPERTIES:\n:ID: proj-a\n:END:\n"
        "** TODO t0002 Second\n:PROPERTIES:\n:BLOCKER: ids(proj-a ref)\n:END:\n"
        "** TODO t0003 Plain\n"
    )
    by_line = dependencies.dependencies_by_line(text)

    second = by_line[10]
    assert second.status == "unevaluated"  # "* Reference" has no TODO state
    assert [(link.text, link.task_id) for link in second.prerequisites] == [
        ("t0001 First", "t0001"),
        ("Reference", None),
    ]
    assert [link.task_id for link in by_line[6].dependents] == ["t0002"]
    assert by_line[6].has_details is True
    assert by_line[14].has_details is False


def test_blocker_edit_preserves_drawer_source_and_reuses_org_ids() -> None:
    # Each edit touches only the necessary drawers and leaves existing Org IDs verbatim.
    original = (
        fixture_text("ids(proj-a) !done?").replace(
            ":BLOCKER:", ":other: unchanged\n  :blocker:  "
        )
        + "** TODO t0003 Third\nDEADLINE: <2026-11-30 Mon>\nBody stays\n"
    )
    added = dependencies.BlockerEditor(original, "My Project").edit("t0002", "t0003")
    expected = original.replace(
        "ids(proj-a) !done?", "ids(proj-a My-Project-t0003) !done?"
    ).replace(
        "Body stays\n", ":PROPERTIES:\n:ID: My-Project-t0003\n:END:\nBody stays\n",
    )
    assert added == expected
    removed = dependencies.BlockerEditor(added, "renamed").edit("t0002", "t0001", remove=True)
    assert removed == added.replace("ids(proj-a My-Project-t0003)", "ids(My-Project-t0003)")
    final = dependencies.BlockerEditor(removed, "renamed").edit("t0002", "t0003", remove=True)
    assert final == removed.replace("  :blocker:   ids(My-Project-t0003) !done?\n", "")


def test_blocker_picker_excludes_cycles_existing_links_and_unusable_targets() -> None:
    # The same safety checks filter candidates and validate the final edit.
    original = (
        fixture_text()
        + "** TODO Without a task ID\n"
        + "** TODO t0003 Third\n"
        + "** TODO t0004 Own ID\n:PROPERTIES:\n:ID: 123-other\n:END:\n"
    )
    editor = dependencies.BlockerEditor(original, "proj")
    assert [task.ref for task in editor.candidates("t0002", add_dependent=False)] == ["t0003", "t0004"]
    assert [task.ref for task in editor.candidates("t0002", add_dependent=True)] == [
        task.ref for task in editor.tasks.values() if task.id not in {"t0001", "t0002"}
    ]
    with pytest.raises(ValueError, match="would create a cycle"):
        editor.edit("t0001", "t0002")
    with pytest.raises(ValueError, match="already linked"):
        editor.edit("t0002", "t0001")
    with pytest.raises(ValueError, match="cannot depend on itself"):
        editor.edit("t0002", "t0002")
    assert ":BLOCKER: ids(proj-a 123-other)" in editor.edit("t0002", "t0004")


@pytest.mark.parametrize("expression", ["previous-sibling", "ids(proj-a)\n:BLOCKER: ids(proj-a)"])
def test_blocker_edit_refuses_unsupported_or_repeated_metadata(expression: str) -> None:
    # A structured edit cannot silently reinterpret an unsafe drawer.
    original = fixture_text(expression) + "** TODO t0003 Third\n"
    editor = dependencies.BlockerEditor(original, "proj")
    with pytest.raises(ValueError, match="unsupported BLOCKER|duplicate BLOCKER"):
        editor.edit("t0002", "t0003")


def test_creating_org_id_cannot_activate_a_cycle_through_a_dangling_link() -> None:
    # Creating an ID resolves all references to it, including ones elsewhere.
    original = (
        fixture_text("ids(proj-t0003)")
        + "** TODO t0003 Third\n:PROPERTIES:\n:BLOCKER: ids(proj-a)\n:END:\n"
        + "** TODO t0004 Fourth\n"
    ).replace(":ID: proj-a", ":ID: proj-a\n:BLOCKER: ids(proj-t0003)")
    editor = dependencies.BlockerEditor(original, "proj")
    with pytest.raises(ValueError, match="would create a cycle"):
        editor.edit("t0004", "t0003")


def test_remove_link_can_address_a_plain_org_heading() -> None:
    # Existing explicit links can be removed even when a heading lacks a task workspace.
    original = (
        "* Reference\n:PROPERTIES:\n:ID: doc\n:END:\n"
        "* Tasks\n** TODO t0001 First\n"
        ":PROPERTIES:\n:BLOCKER: ids(doc)\n:END:\nBody\n"
    )
    editor = dependencies.BlockerEditor(original, "demo")
    assert editor.remove_link("t0001", 0, prerequisite=True) == original.replace(
        ":PROPERTIES:\n:BLOCKER: ids(doc)\n:END:\n", "",
    )


# ---------------------------------------------------------------------------
# t0056.4: completion never leaves a blocker Org would enforce
# ---------------------------------------------------------------------------

from ortasklib import manager, menu, taskui  # noqa: E402


def completion_fixture(state: str = "TODO", blocker: str = "ids(proj-a)", decl: str = "#+TODO: TODO | DONE MOOT\n") -> str:
    return fixture_text(blocker, state).replace("#+TODO: TODO | DONE MOOT\n", decl)


@pytest.mark.parametrize("target", ["DONE", "MOOT"])
def test_completion_check_flags_unmet_blockers_for_every_done_keyword(target: str) -> None:
    # Edna blocks every done keyword, so MOOT is checked like DONE.
    check = dependencies.completion_check(completion_fixture(), "t0002", target)
    assert [link.org_id for link in check.unmet] == ["proj-a"]
    assert check.unmet[0].task_id == "t0001"
    assert check.lines() == ["t0002 is blocked by:", "  TODO t0001 First (unfinished)"]


def test_completion_check_only_judges_moves_into_a_terminal_state() -> None:
    text = completion_fixture()
    assert not dependencies.completion_check(text, "t0002", "TODO").needs_decision
    done = text.replace("** TODO t0002", "** DONE t0002")
    assert not dependencies.completion_check(done, "t0002", "MOOT").needs_decision
    assert not dependencies.completion_check(completion_fixture("DONE"), "t0002", "DONE").needs_decision


def test_completion_check_reports_abandoned_missing_and_malformed_blockers() -> None:
    abandoned = dependencies.completion_check(completion_fixture("MOOT"), "t0002", "DONE")
    assert not abandoned.unmet and [l.org_id for l in abandoned.abandoned] == ["proj-a"]
    assert abandoned.lines()[0] == "t0002 depends on abandoned work:"
    # Undeclared MOOT is not done to Org, so it blocks and says how to fix it.
    undeclared = dependencies.completion_check(completion_fixture("MOOT", decl=""), "t0002", "DONE")
    assert "ort repair declares it" in undeclared.unmet[0].reason
    missing = dependencies.completion_check(
        completion_fixture("DONE", "ids(proj-a gone) !done?"), "t0002", "DONE",
    )
    assert [(l.org_id, l.line_num) for l in missing.unmet] == [("gone", None)]
    malformed = dependencies.completion_check(completion_fixture(blocker="later"), "t0002", "DONE")
    assert malformed.problems and not malformed.unmet
    # Open subtasks are a note while structural blocking is off.
    parent = "* Tasks\n** TODO t0001 Parent\n*** TODO t0001.1 Child\n"
    note = dependencies.completion_check(parent, "t0001", "DONE")
    assert not note.needs_decision and note.lines() == ["note: t0001 has 1 open subtask"]


def test_remove_completion_blockers_keeps_condition_and_drops_empty_property() -> None:
    text = completion_fixture(blocker="ids(proj-a gone) !done?")
    partial = dependencies.remove_completion_blockers(text, "t0002", ["gone"])
    assert ":BLOCKER: ids(proj-a) !done?" in partial
    emptied = dependencies.remove_completion_blockers(text, "t0002", ["gone", "proj-a"])
    assert "BLOCKER" not in emptied and ":ID: proj-a" in emptied


def _done_args(path: Path, **extra) -> argparse.Namespace:
    return argparse.Namespace(file=path, id="t0002", remove_blockers=False, **extra)


def _tty(monkeypatch: pytest.MonkeyPatch, answers: list[str]) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda _prompt="": answers.pop(0))


def test_done_without_a_terminal_refuses_unless_told_to_remove(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys,
) -> None:
    monkeypatch.setenv("ORTASK_LOG", "on")
    monkeypatch.setenv("ORTASK_LOG_DIR", str(tmp_path / "log"))
    path = tmp_path / "tasks.org"
    path.write_text(completion_fixture())
    original = path.read_text()
    assert ortask.cmd_done(_done_args(path)) == 2
    assert path.read_text() == original
    assert "--remove-blockers" in capsys.readouterr().err

    args = _done_args(path)
    args.remove_blockers = True
    assert ortask.cmd_done(args) == 0
    saved = path.read_text()
    assert "** DONE t0002 Second" in saved and "BLOCKER" not in saved
    events = [line for f in (tmp_path / "log").glob("*.jsonl") for line in f.read_text().splitlines()]
    assert json.loads(events[-1])["detail"] == {"removed_blockers": ["proj-a"]}


def test_done_refuses_malformed_blockers_even_with_remove(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ORTASK_LOG", "off")
    path = tmp_path / "tasks.org"
    path.write_text(completion_fixture(blocker="later"))
    args = _done_args(path)
    args.remove_blockers = True
    assert ortask.cmd_done(args) == 2
    assert "TODO t0002" in path.read_text()


def test_done_at_a_terminal_asks_and_cancels_by_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ORTASK_LOG", "off")
    path = tmp_path / "tasks.org"
    path.write_text(completion_fixture())
    original = path.read_text()
    _tty(monkeypatch, [""])
    assert ortask.cmd_done(_done_args(path)) == 1
    assert path.read_text() == original
    _tty(monkeypatch, ["x", "r"])
    assert ortask.cmd_done(_done_args(path)) == 0
    assert "** DONE t0002" in path.read_text() and "BLOCKER" not in path.read_text()


def test_done_with_an_abandoned_prerequisite_warns_or_asks(tmp_path: Path, monkeypatch, capsys) -> None:
    # MOOT prerequisites satisfy Org: kept without a terminal, a choice with one.
    monkeypatch.setenv("ORTASK_LOG", "off")
    path = tmp_path / "tasks.org"
    path.write_text(completion_fixture("MOOT"))
    assert ortask.cmd_done(_done_args(path)) == 0
    assert "abandoned" in capsys.readouterr().err
    assert ":BLOCKER: ids(proj-a)" in path.read_text() and "** DONE t0002" in path.read_text()

    path.write_text(completion_fixture("MOOT"))
    _tty(monkeypatch, ["r"])
    assert ortask.cmd_done(_done_args(path)) == 0
    assert "BLOCKER" not in path.read_text()


def test_orti_completion_removes_blockers_in_one_undoable_edit(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "tasks.org"
    path.write_text(completion_fixture())
    buf = taskui.OrgBuffer(path)
    original = buf.read()
    check = dependencies.completion_check(original, "t0002", "DONE")
    options = taskui._completion_options(check)
    assert [o.status for o in options] == ["REMOVE", "OPEN", "CANCEL"]
    assert all(o.action != "keep" for o in options)
    taskui._complete_task(buf, "t0002", "DONE", options[0].remove)
    assert "** DONE t0002" in buf.read() and "BLOCKER" not in buf.read()
    buf.undo()
    assert buf.read() == original

    abandoned = dependencies.completion_check(completion_fixture("MOOT"), "t0002", "DONE")
    assert [o.status for o in taskui._completion_options(abandoned)] == ["REMOVE", "KEEP", "OPEN", "CANCEL"]


def test_numbered_mark_done_offers_the_completion_choice(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "tasks.org"
    path.write_text(completion_fixture())
    buf = taskui.OrgBuffer(path)
    item = next(i for i in taskui.load_menu_items(buf) if i.task and i.task.ref == "t0002")
    monkeypatch.setattr(menu, "prompt_text", lambda _label: "3")
    taskui._mark_done(buf, item)
    assert buf.read() == path.read_text()
    monkeypatch.setattr(menu, "prompt_text", lambda _label: "1")
    taskui._mark_done(buf, item)
    assert "** DONE t0002" in buf.read() and "BLOCKER" not in buf.read()


def _run_orti(path: Path, keys: str) -> taskui.OrgBuffer:
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(
        manager.Project("demo", path.parent, path), buf, include_done=True,
    )
    with create_pipe_input() as pin:
        with create_app_session(input=pin, output=DummyOutput()):
            pin.send_text(keys)
            controller.run()
    return buf


def _blocked_first(tmp_path: Path) -> Path:
    path = tmp_path / "tasks.org"
    path.write_text(
        "#+TODO: TODO | DONE MOOT\n* Tasks\n"
        "** TODO t0001 First\n:PROPERTIES:\n:BLOCKER: ids(proj-b)\n:END:\n"
        "** TODO t0002 Second\n:PROPERTIES:\n:ID: proj-b\n:END:\n"
    )
    return path


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_orti_toggle_on_a_blocked_task_asks_first(tmp_path: Path) -> None:
    path = _blocked_first(tmp_path)
    original = path.read_text()
    # Shift-Right toggles; Enter accepts the default, Cancel.
    buf = _run_orti(path, "\x1b[1;2C\rq")
    assert path.read_text() == original and not buf.dirty
    # Up twice reaches Remove; Ctrl-S saves.
    _run_orti(path, "\x1b[1;2C\x1b[A\x1b[A\r\x13q")
    saved = path.read_text()
    assert "** DONE t0001 First" in saved and "BLOCKER" not in saved


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_orti_workspace_asks_before_changing_state(tmp_path: Path) -> None:
    # The choice is available before Ctrl-S, and cancel leaves DONE undrafted.
    path = _blocked_first(tmp_path)
    original = path.read_text()
    change_state = "\r" + "\x1b[Z" * 4 + "\r\x1b[C"
    _run_orti(path, change_state + "\r\r\x13\x1bq")
    assert path.read_text() == original

    _run_orti(path, change_state + "\x1b[A\x1b[A\r\r\x13\x1bq")
    saved = path.read_text()
    assert "** DONE t0001 First" in saved and "BLOCKER" not in saved


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_workspace_rechecks_approved_completion_when_blockers_change(tmp_path: Path) -> None:
    # The decision lives in the workspace until save; a new blocker requires fresh approval.
    path = _blocked_first(tmp_path)
    original = path.read_text()
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(
        manager.Project("demo", path.parent, path), buf, include_done=True,
    )
    workspace = controller._focus_view(taskui.load_menu_items(buf)[0])
    session = menu.InlineMenuSession(workspace)
    workspace.on_choice_change(session, 0, 1)
    dialog = session.current_view
    assert dialog.title == "Set t0001 DONE?"
    dialog.on_result(session, menu.MenuResult("select", 0))
    assert session.current_view is workspace
    assert not buf.dirty and path.read_text() == original

    buf.apply_text(original.replace("ids(proj-b)", "ids(proj-b missing)"))
    workspace.on_save(session)
    dialog = session.current_view
    assert dialog.title == "Set t0001 DONE?"
    assert "missing" in dialog.preamble
    assert path.read_text() == original
    dialog.on_result(session, menu.MenuResult("select", 0))
    assert "** DONE t0001 First" in path.read_text()
    assert "BLOCKER" not in path.read_text()
