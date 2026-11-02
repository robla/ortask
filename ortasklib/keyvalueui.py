"""Compact ordered key/value drafts, independent of any source-file format."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from . import menu


@dataclass(frozen=True)
class Field:
    key: str
    value: str
    source: int | None = None


class KeyValueEditor:
    """One child view; the host supplies validation, apply, and editor handoff."""

    def __init__(
        self, fields: tuple[Field, ...], *, title: str,
        validate: Callable[[str, str], None],
        apply: Callable[[tuple[Field, ...]], None],
        external: Callable[[menu.InlineMenuSession, int | None], None],
        owner: object,
    ) -> None:
        self.fields = list(fields)
        self.baseline = fields
        self.validate = validate
        self.apply = apply
        self.external = external
        self.pending: tuple[menu.TextInputView, object, str] | None = None
        self.view = menu.MenuView(
            rows=[], on_result=self.handle, title=title,
            instruction="↵ edit · a add · r rename · d remove · e editor · Ctrl-S apply · Esc cancel",
            actions={key: menu.MenuAction(name, key, description) for key, name, description in (
                ("a", "add", "Add a field"),
                ("r", "rename", "Rename the selected field"),
                ("d", "remove", "Remove the selected field"),
                ("e", "external", "Open the external editor at the selected field"),
                ("c-s", "apply", "Apply this draft to the buffer (does not save the file)"),
            )},
            select_help="Edit a field, or choose Apply / Cancel",
            back_help="Cancel this Properties draft",
            is_dirty=self.dirty, exit_owner=owner, exit_label=title,
            prepare_exit=self.prepare, mark_exit_saved=self.mark_saved,
            discard_exit=self.discard,
        )
        self.refresh()

    def dirty(self) -> bool:
        return tuple(self.fields) != self.baseline or self.pending_dirty()

    def pending_dirty(self) -> bool:
        if self.pending is None:
            return False
        view, session, initial = self.pending
        return view in getattr(session, "views", ()) and view.text != initial

    def mark_saved(self) -> None:
        self.baseline = tuple(self.fields)

    def discard(self) -> None:
        self.fields = list(self.baseline)
        self.refresh()

    def refresh(self) -> None:
        self.view.rows = [menu.MenuRow(i + 1, f.key, f.value or "(empty)")
                          for i, f in enumerate(self.fields)]
        self.view.rows.extend([
            menu.MenuRow(len(self.fields) + 1, "APPLY", "Stage changes and return"),
            menu.MenuRow(len(self.fields) + 2, "CANCEL", "Discard this draft and return"),
        ])
        self.view.summary = f"{len(self.fields)} fields · {'draft changed' if self.dirty() else 'unchanged'}"
        self.view.clamp_selection()

    def prepare(self) -> menu.ExitActionResult:
        if self.pending_dirty():
            return menu.ExitActionResult(False, "Finish the property field with Enter, or cancel it with Esc, before saving and exiting")
        try:
            self.apply(tuple(self.fields))
        except ValueError as exc:
            return menu.ExitActionResult(False, str(exc))
        # The host's current source now has these occurrences in this order.
        # Rebase identities for retries after a failed file save.
        self.fields = [replace(field, source=i) for i, field in enumerate(self.fields)]
        return menu.ExitActionResult(True)

    def apply_and_close(self, session: menu.InlineMenuSession) -> None:
        result = self.prepare()
        if not result.success:
            session.set_transient_message(result.message)
            return
        self.mark_saved()
        session.pop_view()

    def input(self, session: menu.InlineMenuSession, index: int, *, rename: bool) -> None:
        field = self.fields[index]

        def accept(inner: menu.InlineMenuSession, text: str) -> None:
            revised = replace(field, key=text) if rename else replace(field, value=text)
            try:
                self.validate(revised.key, revised.value)
            except ValueError as exc:
                inner.set_transient_message(str(exc))
                return
            self.fields[index] = revised
            self.refresh()
            inner.pop_view()

        view = menu.TextInputView(
            text=field.key if rename else field.value, on_accept=accept,
            title=f"{'Rename' if rename else 'Edit'} {field.key}",
            summary="Enter accepts into the draft; Esc cancels this field edit",
        )
        self.pending = (view, session, view.text)
        session.push_view(view)

    def handle(self, session: menu.InlineMenuSession, result: menu.MenuResult) -> None:
        index = result.index
        if result.action == "select" and index == len(self.fields) + 1:
            self.discard()
            session.pop_view()
        elif result.action == "apply" or (result.action == "select" and index == len(self.fields)):
            self.apply_and_close(session)
        elif result.action == "add":
            def accept(inner: menu.InlineMenuSession, text: str) -> None:
                try:
                    self.validate(text, "")
                except ValueError as exc:
                    inner.set_transient_message(str(exc))
                    return
                self.fields.append(Field(text, ""))
                self.view.selected_index = len(self.fields) - 1
                self.refresh()
                inner.pop_view()
                self.input(inner, len(self.fields) - 1, rename=False)
            view = menu.TextInputView(text="", on_accept=accept, title="New field name")
            self.pending = (view, session, view.text)
            session.push_view(view)
        elif result.action == "external":
            self.open_external(session, index if index is not None and index < len(self.fields) else None)
        elif index is not None and index < len(self.fields):
            if result.action in {"select", "rename"}:
                self.input(session, index, rename=result.action == "rename")
            elif result.action == "remove":
                del self.fields[index]
                self.refresh()

    def open_external(self, session: menu.InlineMenuSession, index: int | None) -> None:
        if not self.dirty():
            self.external(session, index)
            return

        def choose(inner: menu.InlineMenuSession, result: menu.MenuResult) -> None:
            if result.action != "select" or result.index is None:
                return
            if result.index == 0:
                prepared = self.prepare()
                if not prepared.success:
                    inner.set_transient_message(prepared.message)
                    return
                self.mark_saved()
            elif result.index == 1:
                # Map the selected occurrence back to the unmodified drawer.
                source = self.fields[index].source if index is not None else None
                self.discard()
                index_after = next((i for i, f in enumerate(self.fields) if f.source == source), None)
                inner.pop_view()
                self.external(inner, index_after)
                return
            else:
                inner.pop_view()
                return
            inner.pop_view()
            self.external(inner, index)

        session.push_view(menu.MenuView(
            rows=[menu.MenuRow(1, "APPLY", "Apply draft and open external editor"),
                  menu.MenuRow(2, "DISCARD", "Discard draft and open external editor"),
                  menu.MenuRow(3, "CONTINUE", "Keep editing Properties")],
            on_result=choose, title="Properties draft before external editing",
            summary="The external editor uses the real file; pending buffer changes will be saved.",
            selected_index=2,
        ))
