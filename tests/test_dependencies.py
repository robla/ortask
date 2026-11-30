from __future__ import annotations

import argparse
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
    assert ":BLOCKER: ids(proj-a)" in out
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
