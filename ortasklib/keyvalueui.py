"""Flat 1-level ordered key/value list, independent of any source-file format.

Edits commit immediately through the host's ``apply`` callback (into an
in-memory file buffer with undo/redo), so ``Esc`` simply goes back one level
without discarding accepted changes and ``Ctrl-S`` retains its suite-wide
meaning of saving the backing file to disk.
"""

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
    """One child list view; the host supplies validation, staging, and save/undo."""

    def __init__(
        self,
        fields: tuple[Field, ...],
        *,
        title: str,
        validate: Callable[[str, str], None],
        apply: Callable[[tuple[Field, ...]], None],
        external: Callable[[menu.InlineMenuSession, int | None], None],
        save: Callable[[menu.InlineMenuSession], None] | None = None,
        undo: Callable[[menu.InlineMenuSession], tuple[Field, ...] | None] | None = None,
        redo: Callable[[menu.InlineMenuSession], tuple[Field, ...] | None] | None = None,
        noun: tuple[str, str] = ("field", "fields"),
        extra_summary: str | None = None,
        empty_text: str = "(none — press a to add or e for editor)",
        owner: object = None,
    ) -> None:
        self.fields = list(fields)
        self.validate = validate
        self.apply = apply
        self.external = external
        self.save = save
        self.undo = undo
        self.redo = redo
        self.noun = noun
        self.extra_summary = extra_summary
        self.pending: tuple[menu.TextInputView, object, str] | None = None

        actions: dict[str, menu.MenuAction] = {
            "a": menu.MenuAction("add", "a", f"Add a {noun[0]}"),
            "r": menu.MenuAction("rename", "r", f"Rename the selected {noun[0]}"),
            "d": menu.MenuAction("remove", "d", f"Remove the selected {noun[0]}"),
            "e": menu.MenuAction("external", "e", f"Open the external editor at the selected {noun[0]}"),
        }
        hints = ["↵ edit", "a add", "r rename", "d remove", "e editor"]
        if save is not None:
            actions["c-s"] = menu.MenuAction("save", "C-s", "Save the file to disk")
            hints.append("Ctrl-S save")
        if undo is not None:
            actions["c-_"] = menu.MenuAction("undo", "C-/", "Undo the most recent buffered edit")
            hints.append("C-/ undo")
        if redo is not None:
            actions["c-r"] = menu.MenuAction("redo", "C-r", "Redo the most recently undone edit")
        hints.append("Esc back")

        self.view = menu.MenuView(
            rows=[],
            on_result=self.handle,
            title=title,
            instruction=" · ".join(hints),
            empty_text=empty_text,
            actions=actions,
            select_help=f"Edit the selected {noun[0]}'s value",
            back_help="Return to the previous view",
            is_dirty=self.pending_dirty,
            exit_owner=owner,
            exit_label=title,
            prepare_exit=self.prepare,
            mark_exit_saved=self.clear_pending,
            discard_exit=self.clear_pending,
        )
        self.refresh()

    def dirty(self) -> bool:
        """True only while a child text prompt holds unaccepted characters."""
        return self.pending_dirty()

    def pending_dirty(self) -> bool:
        if self.pending is None:
            return False
        view, session, initial = self.pending
        return view in getattr(session, "views", ()) and view.text != initial

    def clear_pending(self) -> None:
        self.pending = None

    def refresh(self) -> None:
        self.view.rows = [
            menu.MenuRow(i + 1, f.key, f.value or "(empty)")
            for i, f in enumerate(self.fields)
        ]
        count = len(self.fields)
        word = self.noun[0] if count == 1 else self.noun[1]
        parts = [f"{count} {word}"]
        if self.extra_summary:
            parts.append(self.extra_summary)
        self.view.summary = " · ".join(parts)
        self.view.clamp_selection()

    def _commit(self, candidate: list[Field]) -> None:
        self.apply(tuple(candidate))
        # The host's buffer now holds these occurrences in this exact order.
        self.fields = [replace(field, source=i) for i, field in enumerate(candidate)]
        self.refresh()

    def prepare(self) -> menu.ExitActionResult:
        if self.pending_dirty():
            return menu.ExitActionResult(
                False,
                f"Finish the {self.noun[0]} input with Enter, or cancel it with Esc, before saving and exiting",
            )
        return menu.ExitActionResult(True)

    def input(self, session: menu.InlineMenuSession, index: int, *, rename: bool) -> None:
        field = self.fields[index]

        def accept(inner: menu.InlineMenuSession, text: str) -> None:
            revised = replace(field, key=text) if rename else replace(field, value=text)
            try:
                self.validate(revised.key, revised.value)
                if revised != field:
                    candidate = list(self.fields)
                    candidate[index] = revised
                    self._commit(candidate)
            except ValueError as exc:
                inner.set_transient_message(str(exc))
                return
            self.clear_pending()
            inner.pop_view()

        view = menu.TextInputView(
            text=field.key if rename else field.value,
            on_accept=accept,
            title=f"{'Rename' if rename else 'Edit'} {field.key}",
            summary="Enter stages change; Esc cancels this edit",
        )
        self.pending = (view, session, view.text)
        session.push_view(view)

    def _add_flow(self, session: menu.InlineMenuSession) -> None:
        def accept_name(inner: menu.InlineMenuSession, key: str) -> None:
            try:
                self.validate(key, "")
            except ValueError as exc:
                inner.set_transient_message(str(exc))
                return
            self.clear_pending()
            inner.pop_view()

            def accept_value(value_session: menu.InlineMenuSession, value: str) -> None:
                try:
                    self.validate(key, value)
                    self._commit([*self.fields, Field(key, value)])
                except ValueError as exc:
                    value_session.set_transient_message(str(exc))
                    return
                self.view.selected_index = len(self.fields) - 1
                self.refresh()
                self.clear_pending()
                value_session.pop_view()

            value_view = menu.TextInputView(
                text="",
                on_accept=accept_value,
                title=f"Edit {key}",
                summary="Enter stages change (empty value allowed); Esc cancels",
            )
            self.pending = (value_view, inner, value_view.text)
            inner.push_view(value_view)

        name_view = menu.TextInputView(
            text="",
            on_accept=accept_name,
            title=f"New {self.noun[0]} name",
            summary="Enter chooses name, then enter value; Esc cancels",
        )
        self.pending = (name_view, session, name_view.text)
        session.push_view(name_view)

    def handle(self, session: menu.InlineMenuSession, result: menu.MenuResult) -> None:
        index = result.index
        has_selected = index is not None and 0 <= index < len(self.fields)
        if result.action == "add":
            self._add_flow(session)
        elif result.action == "external":
            self.external(session, index if has_selected else None)
        elif result.action == "save" and self.save is not None:
            self.save(session)
        elif result.action == "undo" and self.undo is not None:
            updated = self.undo(session)
            if updated is not None:
                self.fields = list(updated)
                self.refresh()
        elif result.action == "redo" and self.redo is not None:
            updated = self.redo(session)
            if updated is not None:
                self.fields = list(updated)
                self.refresh()
        elif has_selected:
            assert index is not None
            if result.action in {"select", "rename"}:
                self.input(session, index, rename=result.action == "rename")
            elif result.action == "remove":
                candidate = [f for i, f in enumerate(self.fields) if i != index]
                try:
                    self._commit(candidate)
                except ValueError as exc:
                    session.set_transient_message(str(exc))
