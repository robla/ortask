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

    def replace_view(self, view) -> None:
        self.views[-1] = view

    def set_transient_message(self, text) -> None:
        self.messages.append(text)


def test_generic_draft_edit_cancel_and_external_confirmation() -> None:
    # Drafts do not reach the host until Apply; e offers apply/discard/continue.
    applied = []
    opened = []
    editor = keyvalueui.KeyValueEditor(
        (keyvalueui.Field("ID", "one", 0),), title="Fields",
        validate=validate_property, apply=applied.append,
        external=lambda _s, index: opened.append(index), owner=object(),
    )
    session = Session(editor.view)
    editor.handle(session, menu.MenuResult("select", 0))
    field = session.views[-1]
    field.on_accept(session, "two")
    assert not applied and editor.dirty()
    editor.handle(session, menu.MenuResult("external", 0))
    warning = session.views[-1]
    warning.on_result(session, menu.MenuResult("select", 2))
    assert not applied and not opened
    editor.handle(session, menu.MenuResult("external", 0))
    session.views[-1].on_result(session, menu.MenuResult("select", 0))
    assert applied[0][0].value == "two" and opened == [0]


def test_generic_editor_tracks_unaccepted_text_for_global_exit() -> None:
    # Ctrl-X cannot silently drop a field still being typed before Enter.
    editor = keyvalueui.KeyValueEditor(
        (keyvalueui.Field("ID", "one", 0),), title="Fields", validate=validate_property,
        apply=lambda _f: pytest.fail("unfinished input applied"),
        external=lambda _s, _i: None, owner=object(),
    )
    session = Session(editor.view)
    editor.input(session, 0, rename=False)
    session.views[-1].text = "unfinished"
    assert editor.dirty()
    assert not editor.prepare().success
    session.pop_view()  # Esc cancels the field.
    assert not editor.dirty()


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_workspace_properties_apply_save_undo_and_stale_draft(tmp_path: Path) -> None:
    # Applying fields preserves a Body draft; stale drawers cannot be overwritten.
    text = "* Tasks\n** TODO t0001 Work\n:PROPERTIES:\n:ID: one\n:END:\nProse\n"
    path = tmp_path / "tasks.org"
    path.write_text(text)
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(manager.Project("demo", tmp_path, path), buf, True)
    item = taskui.load_menu_items(buf)[0]
    workspace = controller._focus_view(item)
    workspace.focus_targets[4].buffer.set_document(taskui.Document("Draft prose"), bypass_readonly=True)
    session = Session(workspace)
    workspace.on_activate(session, 2)
    more = session.views[-1]
    more.on_result(session, menu.MenuResult("select", 0))
    fields = session.views[-1]
    fields.on_result(session, menu.MenuResult("select", 0))
    session.views[-1].on_accept(session, "two")
    controller.session = session
    assert controller.exit_concern().dirty
    fields.on_result(session, menu.MenuResult("apply", None))
    assert ":ID: two" in buf.read() and path.read_text() == text
    assert workspace.focus_targets[4].text == "Draft prose"
    assert workspace.prepare_exit().success
    assert ":ID: two" in buf.read() and "Draft prose" in buf.read()
    buf.save()
    assert ":ID: two" in path.read_text()

    more.on_result(session, menu.MenuResult("select", 0))
    stale = session.views[-1]
    stale.on_result(session, menu.MenuResult("select", 0))
    session.views[-1].on_accept(session, "three")
    buf.apply_text(buf.read().replace(":ID: two", ":ID: elsewhere"))
    stale.on_result(session, menu.MenuResult("apply", None))
    assert "changed while" in session.messages[-1]
    assert ":ID: elsewhere" in buf.read()
    assert buf.undo()
    assert ":ID: two" in buf.read()


def test_generic_editor_add_rename_remove_cancel() -> None:
    # Empty values and repeated occurrences survive; Cancel stages nothing.
    applied = []
    editor = keyvalueui.KeyValueEditor(
        (), title="Fields", validate=validate_property, apply=applied.append,
        external=lambda _s, _i: None, owner=object(),
    )
    session = Session(editor.view)
    editor.handle(session, menu.MenuResult("add", None))
    session.views[-1].on_accept(session, "CUSTOM")
    session.views[-1].on_accept(session, "")
    editor.handle(session, menu.MenuResult("rename", 0))
    session.views[-1].on_accept(session, "RENAMED")
    assert editor.fields[0].key == "RENAMED" and editor.fields[0].value == ""
    editor.handle(session, menu.MenuResult("remove", 0))
    assert not editor.fields
    editor.handle(session, menu.MenuResult("select", 1))
    assert not session.views and not applied


@pytest.mark.skipif(menu.Application is None, reason="prompt_toolkit not installed")
def test_compact_properties_keyboard_apply_and_save(tmp_path: Path) -> None:
    # Actual keystrokes apply a field to the buffer, then save from the workspace.
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    path = tmp_path / "tasks.org"
    original = "* Tasks\n** TODO t0001 Work\n:PROPERTIES:\n:CUSTOM: old\n:END:\nProse\n"
    path.write_text(original)
    buf = taskui.OrgBuffer(path)
    controller = taskui.InteractiveTaskController(manager.Project("demo", tmp_path, path), buf, True)
    with create_pipe_input() as pin, create_app_session(input=pin, output=DummyOutput()):
        # Task, More, Properties, selected field, replace value, Apply, Back,
        # workspace Save, then clean global exit.
        pin.send_text("\r\x1b[Z\r\r\r\x15updated\r\x13\x1b\x13\x18")
        controller.run()
    assert path.read_text() == original.replace(":CUSTOM: old", ":CUSTOM: updated")


def test_property_draft_rebases_occurrences_after_prepare_retry() -> None:
    # A failed disk save may be retried after deleting a field and editing again.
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
    assert editor.prepare().success
    editor.input(session, 0, rename=False)
    session.views[-1].on_accept(session, "revised")
    assert editor.prepare().success
    assert ":B: revised" in current[0] and ":A:" not in current[0]
