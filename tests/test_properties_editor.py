from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import orglib
from orglib.properties import PropertyValue, property_values, replace_properties, validate_property
from ortasklib import keyvalueui, manager, menu, taskui


def entry(text: str) -> orglib.OutlineEntry:
    return orglib.parse(text).outline()[1]


def test_property_edits_preserve_source_and_repeated_occurrences() -> None:
    # Renaming/updating one occurrence leaves other fields and source exact.
    text = (
        "Intro\r\n* Tasks\r\n** TODO t0001 Work\r\nDEADLINE: <2026-11-02 Mon>\r\n"
        "  :PROPERTIES:\r\n  :CUSTOM:   first  \r\n:custom: second\r\n:END:\r\n"
        "Prose\r\n*** TODO t0001.1 Child\r\nTail"
    )
    fields = property_values(entry(text))
    assert replace_properties(text, entry(text), fields) == text
    revised = replace_properties(text, entry(text), (fields[0], PropertyValue("RENAMED", "changed", 1)))
    assert revised == text.replace(":custom: second", ":RENAMED: changed")


@pytest.mark.parametrize("planning", ["", "DEADLINE: <2026-11-02 Mon>\n"])
def test_property_drawer_creation_and_removal(planning: str) -> None:
    # Creating/deleting a drawer preserves planning, prose, and child headings.
    text = f"* Tasks\n** TODO t0001 Work\n{planning}Prose\n*** TODO t0001.1 Child\n"
    revised = replace_properties(text, entry(text), (PropertyValue("CUSTOM", ""),))
    assert f"{planning}:PROPERTIES:\n:CUSTOM: \n:END:\nProse" in revised
    assert replace_properties(revised, entry(revised), ()) == text


def test_property_creation_after_heading_without_newline() -> None:
    # An EOF heading needs a separating newline before the new drawer.
    text = "* Tasks\n** TODO t0001 Work"
    revised = replace_properties(text, entry(text), (PropertyValue("ID", "x"),))
    assert revised == text + "\n:PROPERTIES:\n:ID: x\n:END:\n"


def test_unchanged_empty_drawer_is_preserved() -> None:
    # Opening and applying an existing empty drawer is a source-preserving no-op.
    text = "* Tasks\n** TODO t0001 Work\n:PROPERTIES:\n:END:\nProse\n"
    assert replace_properties(text, entry(text), ()) == text


@pytest.mark.parametrize("key,value", [("", "x"), ("bad name", "x"), ("bad:name", "x"),
                                       ("END", "x"), ("properties", "x"), ("KEY", "a\nb")])
def test_property_validation(key: str, value: str) -> None:
    # Invalid keys and multiline Org values cannot inject drawer structure.
    with pytest.raises(ValueError):
        validate_property(key, value)


def test_malformed_drawer_is_not_rewritten() -> None:
    # A broken drawer remains an external-repair case, even through the adapter.
    text = "* Tasks\n** TODO t0001 Work\n:PROPERTIES:\nbad line\n:END:\nProse\n"
    with pytest.raises(ValueError, match="Repair"):
        replace_properties(text, entry(text), ())


class Session:
    def __init__(self, *views) -> None:
        self.views = list(views)
        self.messages: list[str] = []

    def push_view(self, view) -> None:
        self.views.append(view)

    def pop_view(self, message=None) -> None:
        self.views.pop()
        if message is not None:
            self.messages.append(message)

    def replace_view(self, view) -> None:
        self.views[-1] = view

    def set_message(self, text) -> None:
        if text is not None:
            self.messages.append(text)

    def set_outcome(self, text) -> None:
        if text is not None:
            self.messages.append(text)

    def set_transient_message(self, text) -> None:
        self.messages.append(text)


def test_generic_editor_stages_immediately_without_apply_or_cancel_rows() -> None:
    # Enter stages straight through apply; Esc back keeps staged changes; e opens directly.
    applied = []
    opened = []
    editor = keyvalueui.KeyValueEditor(
        (keyvalueui.Field("ID", "one", 0),),
        title="Fields",
        validate=validate_property,
        apply=applied.append,
        external=lambda _s, index: opened.append(index),
        owner=object(),
    )
    assert [row.status for row in editor.view.rows] == ["ID"]
    session = Session(editor.view)
    editor.handle(session, menu.MenuResult("select", 0))
    field = session.views[-1]
    field.on_accept(session, "two")
    assert len(applied) == 1 and applied[0][0].value == "two"
    assert not editor.dirty()
    editor.handle(session, menu.MenuResult("external", 0))
    assert opened == [0]


def test_generic_editor_tracks_unaccepted_text_for_global_exit() -> None:
    # Ctrl-X cannot silently drop a field still being typed before Enter.
    editor = keyvalueui.KeyValueEditor(
        (keyvalueui.Field("ID", "one", 0),),
        title="Fields",
        validate=validate_property,
        apply=lambda _f: pytest.fail("unfinished input applied"),
        external=lambda _s, _i: None,
        owner=object(),
    )
    session = Session(editor.view)
    editor.input(session, 0, rename=False)
    session.views[-1].text = "unfinished"
    assert editor.dirty()
    assert not editor.prepare().success
    session.pop_view()  # Esc cancels the field.
    assert not editor.dirty()


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_workspace_properties_stage_save_undo_and_stale_guard(tmp_path: Path) -> None:
    # Immediate property staging preserves a Body draft, supports C-/ undo, and refuses stale overwrites.
    text = "* Tasks\n** TODO t0001 Work\n:PROPERTIES:\n:ID: one\n:END:\nProse\n"
    path = tmp_path / "tasks.org"
    path.write_text(text)
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(manager.Project("demo", tmp_path, path), buf, True)
    item = taskui.load_menu_items(buf)[0]
    workspace = controller._focus_view(item)
    workspace.focus_targets[6].buffer.set_document(taskui.Document("Draft prose"), bypass_readonly=True)
    session = Session(workspace)
    workspace.on_activate(session, 3)
    fields = session.views[-1]
    assert fields.title == "Properties: t0001"
    fields.on_result(session, menu.MenuResult("select", 0))
    session.views[-1].on_accept(session, "two")
    controller.session = session
    assert ":ID: two" in buf.read() and path.read_text() == text
    assert workspace.focus_targets[6].text == "Draft prose"
    # Undo and redo work directly inside Properties.
    fields.on_result(session, menu.MenuResult("undo", None))
    assert ":ID: one" in buf.read() and fields.rows[0].text == "one"
    fields.on_result(session, menu.MenuResult("redo", None))
    assert ":ID: two" in buf.read() and fields.rows[0].text == "two"
    # Ctrl-S inside Properties saves both the staged property and the workspace Body draft to disk.
    fields.on_result(session, menu.MenuResult("save", None))
    saved = path.read_text()
    assert ":ID: two" in saved and "Draft prose" in saved

    # If the buffer drawer changes externally while Properties is open, editing refuses overwrite.
    fields.on_result(session, menu.MenuResult("select", 0))
    buf.apply_text(buf.read().replace(":ID: two", ":ID: elsewhere"))
    session.views[-1].on_accept(session, "three")
    assert "changed while" in session.messages[-1]
    assert ":ID: elsewhere" in buf.read()


def test_generic_editor_add_cancel_rename_remove() -> None:
    # Canceling value entry during Add leaves fields untouched; accepted edits stage immediately.
    applied = []
    editor = keyvalueui.KeyValueEditor(
        (),
        title="Fields",
        validate=validate_property,
        apply=applied.append,
        external=lambda _s, _i: None,
        owner=object(),
    )
    session = Session(editor.view)
    # Canceling at the value step does not add a half-created empty key.
    editor.handle(session, menu.MenuResult("add", None))
    session.views[-1].on_accept(session, "CUSTOM")
    session.pop_view()
    assert not editor.fields and not applied

    # Accepting empty value stages one field; rename and remove each stage immediately.
    editor.handle(session, menu.MenuResult("add", None))
    session.views[-1].on_accept(session, "CUSTOM")
    session.views[-1].on_accept(session, "")
    assert len(applied) == 1 and editor.fields[0].key == "CUSTOM" and editor.fields[0].value == ""
    editor.handle(session, menu.MenuResult("rename", 0))
    session.views[-1].on_accept(session, "RENAMED")
    assert editor.fields[0].key == "RENAMED" and applied[-1][0].key == "RENAMED"
    editor.handle(session, menu.MenuResult("remove", 0))
    assert not editor.fields and applied[-1] == ()


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_flat_properties_keyboard_edit_esc_keeps_change_and_ctrl_s_saves(tmp_path: Path) -> None:
    # Enter on Properties opens the 1-level list; Enter on value stages; Esc keeps it; Ctrl-S writes disk.
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    path = tmp_path / "tasks.org"
    original = "* Tasks\n** TODO t0001 Work\n:PROPERTIES:\n:CUSTOM: old\n:END:\nProse\n"
    path.write_text(original)
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(manager.Project("demo", tmp_path, path), buf, True)
    with create_pipe_input() as pin, create_app_session(input=pin, output=DummyOutput()):
        # Open task -> Shift-Tab to Properties (1) -> Enter -> Enter on CUSTOM ->
        # replace value -> Enter (stages) -> Esc (back to workspace, change kept!) ->
        # Ctrl-S (saves disk) -> Ctrl-X (clean exit).
        pin.send_text("\r\x1b[Z\x1b[Z\r\r\x15updated\r\x1b\x13\x18")
        controller.run()
    assert path.read_text() == original.replace(":CUSTOM: old", ":CUSTOM: updated")


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_ctrl_s_inside_properties_saves_file_directly(tmp_path: Path) -> None:
    # Ctrl-S inside Properties writes the Org file to disk without needing to back out first.
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    path = tmp_path / "tasks.org"
    original = "* Tasks\n** TODO t0001 Work\n:PROPERTIES:\n:CUSTOM: old\n:END:\nProse\n"
    path.write_text(original)
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(manager.Project("demo", tmp_path, path), buf, True)
    with create_pipe_input() as pin, create_app_session(input=pin, output=DummyOutput()):
        # Open task -> Shift-Tab to Properties -> Enter -> Enter on CUSTOM ->
        # replace value -> Enter -> Ctrl-S right in Properties -> Ctrl-X exit.
        pin.send_text("\r\x1b[Z\x1b[Z\r\r\x15saved-here\r\x13\x18")
        controller.run()
    assert path.read_text() == original.replace(":CUSTOM: old", ":CUSTOM: saved-here")


def test_property_occurrences_rebase_across_sequential_commits() -> None:
    # Removing a field rebases source indices so subsequent edits target the remaining occurrence.
    text = "* Tasks\n** TODO t0001 Work\n:PROPERTIES:\n:A: a\n:B: b\n:END:\nProse\n"
    current = [text]

    def apply(fields):
        current[0] = replace_properties(current[0], entry(current[0]), tuple(
            PropertyValue(f.key, f.value, f.source) for f in fields
        ))

    editor = keyvalueui.KeyValueEditor(
        tuple(keyvalueui.Field(v.key, v.value, v.source) for v in property_values(entry(text))),
        title="Properties", validate=validate_property, apply=apply,
        external=lambda _s, _i: None, owner=object(),
    )
    session = Session(editor.view)
    editor.handle(session, menu.MenuResult("remove", 0))
    editor.input(session, 0, rename=False)
    session.views[-1].on_accept(session, "revised")
    assert ":B: revised" in current[0] and ":A:" not in current[0]
