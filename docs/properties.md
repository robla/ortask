# Properties editor

**Status:** `t0016.5.1` is implemented and simplified (2026-11-26). The task
workspace separates metadata from `Body`, exposes `[ Properties (N) ]` directly
on the top metadata row, and edits properties in a flat 1-level list without an
intermediate `More…` menu or separate `APPLY`/`CANCEL` draft layer. Dependencies (`t0056.2`) sits beside Properties on that row.
Use Dependencies for structured blocker editing (`t0056.3`). Tag editing remains in `t0016.5`.

## Use

Select `[ Properties (N) ]` from the task workspace's State/Priority row. The
button always shows the current property count (`Properties (0)`,
`Properties (2)`, or `Properties !` when the drawer has a syntax error). Any
leading Org planning line (`SCHEDULED:`, `DEADLINE:`, `CLOSED:`) appears
read-only in both the workspace summary and the Properties header summary.

The Properties screen shows one row per property occurrence in source order,
including repeated names and empty values:

| Key | Action |
|---|---|
| Enter | Edit the selected value; Enter in the prompt stages it in `OrgBuffer` |
| `a` | Add a property: enter its name, then its value (Esc at either prompt cancels) |
| `r` | Rename the selected property |
| `d` | Remove the selected occurrence immediately |
| `C-/` / `C-r` | Undo or redo the most recent buffered edit in place |
| `Ctrl-S` | Save all buffered edits (and any workspace field drafts) to disk |
| `Esc`, `b`, or `q` | Return to the task workspace (staged edits stay in `OrgBuffer`) |
| `e` | Open the configured external editor at the selected property line |

`Esc` inside a single-line name/value input cancels only that prompt. Property
names cannot be empty, contain spaces or colons, or use the drawer delimiters
`END` or `PROPERTIES`. Org values are single-line; long values scroll
horizontally. Validation errors keep the input prompt open. Removing the last
property removes the `:PROPERTIES:`/`:END:` shell.

Because accepted changes commit directly as labeled `OrgBuffer` transactions:

- Pressing `Esc` in `Properties` returns to the workspace **without** discarding
  edits, matching task-list edits and `v` Filter and Sort.
- `Ctrl-S` keeps its suite-wide meaning: save the `.org` file to disk.
- Unrelated `Title`/`Body` drafts in the parent workspace stay intact across
  property edits.
- Global exit (`C-x`) checks `OrgBuffer` dirty state and warns if a property
  text prompt still holds unaccepted characters.

## External editing and errors

Decision (RobLa, 2026-11-01 & 2026-11-25): keep external-editor (`$VISUAL` /
`$EDITOR`, e.g. Emacs) access fast and direct, with source-line targeting and
confirmation before opening at a parsing error:

- **From the task workspace (navigation mode):** pressing `e` opens the external
  editor at the task heading—or directly at the `:PROPERTIES:` drawer / planning
  line when `[ Properties (N) ]` is focused. While actively typing in `Title` or
  `Body`, `e` inserts text normally.
- **From `Properties`:** pressing `e` opens the external editor at the selected
  property line (or at the drawer/planning/heading line when no properties
  exist). Because property edits are already staged in `OrgBuffer`, no extra
  `Properties` draft prompt is needed; pending `OrgBuffer` changes are flushed to
  disk before suspending the TUI, and unapplied workspace `Title`/`Body` drafts
  still prompt `Save / Continue / Discard` first.
- **Malformed drawers (`[ Properties ! ]`):** a malformed, repeated, or
  misplaced drawer stays visible in `Body` so suspect text is never hidden.
  Activating `[ Properties ! ]` (or pressing `e` on it) opens a `Continue / Back`
  confirmation before launching the external editor at the earliest problem line.
- **Numbered fallback:** retains `m` for external property editing.

## Source and reuse boundaries

- **Generic UI:** `ortasklib/keyvalueui.py` owns the flat 1-level key/value
  list, add/edit/rename/remove flows, and host callbacks (`validate`, `apply`,
  `external`, `save`, `undo`, `redo`). It knows no Org delimiters, task IDs, or
  dependency syntax.
- **Org adapter:** `orglib/properties.py` validates property syntax and patches
  only the drawer. Unchanged occurrences retain their source text; changed
  fields preserve surrounding spacing, and prose/planning/children stay intact.
- **Host:** `taskui` resolves the task, checks for concurrent drawer changes,
  stages labeled `OrgBuffer` transactions, and coordinates external-editor
  handoff and disk saves. `textbuffer.py` stays format-neutral.

The metadata/prose split keeps `TodoItem.body_lines` unchanged for other
callers. Leading planning lines and healthy property drawers stay out of `Body`,
and `Body` edits cannot overwrite metadata. Known existing limitation: the
file/buffer write path normalizes CRLF to LF even though the pure drawer adapter
preserves CRLF input.
