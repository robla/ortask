# Properties editor

**Status:** `t0016.5.1` is implemented. The workspace separates metadata from
Body and provides a compact key/value editor. Dependency navigation/editing
remain `t0056.2`/`t0056.3`; tag editing remains in `t0016.5`.

## Use

Open `More…` → `PROPERTIES [N]` from the task workspace. The child screen shows
one row per field in source order, including repeated names and empty values.
It adds no permanent rows above Body.

| Key | Action |
|---|---|
| Enter | Edit the selected value; Enter in the input accepts it into the draft |
| `a` | Add a field: enter its name, then its value |
| `r` | Rename the selected field |
| `d` | Remove the selected occurrence |
| Ctrl-S or APPLY | Stage the draft in the buffer and return to More |
| Esc, Back, or CANCEL | Discard this Properties draft |
| `e` | Open the configured external editor at the selected property line |

Esc in a field input cancels just that input. Names cannot be empty, contain
spaces/colons, or use the drawer delimiters END/PROPERTIES. Org values are
single-line; long values use a horizontally scrolling input. Validation errors
keep the input open. Removing all fields removes the drawer shell; applying an
unchanged empty drawer preserves it.

Apply does **not** save the file. Back from More returns to the workspace;
workspace Ctrl-S saves the buffered changes. Unrelated title/body drafts stay
intact. Applied property edits are labeled buffer transactions and can be
undone/redone from the task list. The global exit gateway also sees Properties
drafts. Finish an active field with Enter or cancel it with Esc before asking
that gateway to save and exit.

## External editing and errors

Decision (RobLa, 2026-11-01): provide the same editor handoff as task-list `e`,
with source-line targeting and confirmation before opening at a parsing error.
The compact editor's `e` follows that path. It opens at the selected property,
or at the drawer/heading when no field is selected. With a Properties draft,
choose Apply, Discard, or Continue first. Workspace field drafts then get the
existing Save/Continue/Discard choice. The external handoff saves pending buffer
changes to the real file, suspends the TUI, and reloads on return to the
workspace. It uses VISUAL/EDITOR, not a hard-coded editor.

A malformed, repeated, or misplaced drawer stays visible in Body and shows
`[!]`. Structured editing refuses it; the existing Continue/Back prompt offers
external repair at the earliest problem line. No replacement range is guessed.
Planning remains read-only in More, with external editing at its source line.
The numbered fallback retains `m` for external property editing.

## Source and reuse boundaries

- **Generic UI:** `ortasklib/keyvalueui.py` owns ordered field drafts, navigation,
  validation feedback, Apply/Cancel, and an external-editor callback. It knows
  no Org delimiters, task IDs, or dependency syntax.
- **Org adapter:** `orglib/properties.py` validates property syntax and patches
  only the drawer. Unchanged occurrences retain their source text; changed
  fields preserve surrounding spacing, and prose/planning/children stay intact.
- **Host:** `taskui` resolves the task, detects stale drawer drafts, and stages
  one labeled `OrgBuffer` transaction. `textbuffer.py` stays format-neutral.
  Existing logging records a property edit as a body change.

The metadata/prose split keeps `TodoItem.body_lines` unchanged for other
callers (Claude's earlier recommendation). Leading planning lines and healthy
property drawers stay out of Body, with or without both being present. Other
drawers, such as LOGBOOK, remain in Body. Body edits cannot overwrite metadata.

Known existing limitation: the file/buffer write path normalizes CRLF to LF.
The new pure drawer adapter preserves CRLF input, but this does not establish
end-to-end line-ending preservation through the existing host.

## Follow-up

Recommendation (Codex): retain the ordered occurrence model for future generic
key/value uses. A header-format adapter can supply different validation and
continuation handling; multiline-value editing would also need an extension
to the current single-line input. RFC-style header support is not implemented.
Dependency-specific validation, ID creation, and cycle checks belong to
`t0056.3`, not this generic field editor. Require focused coverage and a passing
full regression suite for subsequent code changes.
