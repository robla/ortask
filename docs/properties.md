# Property editor: design and delivery plan

**Status:** the first version of `t0016.5.1` is implemented: an external-editor
handoff, described below. `t0016.5.1` stays open, because RobLa wants a proper
property editor after it. The rest of this document is the design for that
editor. Tag editing remains in `t0016.5`. Task status lives in `tasks.org`.

**Direction (RobLa, 2026-11-01):** design the property drawer editor now, with a
path toward a compact generic key/value editor usable for RFC-822-style headers.
The generic design below is Recommendation (Codex), not an approved expansion
of `t0016.5.1`.

## Already decided

Decisions (RobLa, 2026-10-30, recorded by Gemini and Claude):

- Keep the compact primary metadata row; `More…` opens `Properties [N]` as a
  child screen. Blocked status stays visible above Body.
- Body edits prose only. A leading planning line and property drawer form a
  metadata prefix, including when the planning line has no drawer. Planning
  is read-only in `More…`; edit it through the external editor.
- Keep raw drawer viewing/editing inside orti. Ship this access with the Body
  split, so removing the drawer from Body never removes the ability to edit it.

## First version: the external editor (implemented)

Decision (RobLa, 2026-11-01): the first property editor is the external editor,
opened by the same code as `e` in the `orti` task list, with the cursor on the
`:PROPERTIES:` line. A parse error opens the editor at the error, after an
interstitial message with a "Continue?" prompt. This applies in general to
parsing errors. Today it covers property drawers, the only such error `orti`
locates; new parse-error paths, such as `t0056.2`'s `PROBLEM` rows, should
follow it.

What ships:

- **Body is prose only.** `tasks.task_metadata()` splits a leading planning line
  and a healthy drawer from the prose, for the workspace only.
  `TodoItem.body_lines` keeps its meaning for its other users, so `ort show` and
  the event log still see the drawer; a property edit is logged as a body change.
- **Body cannot write metadata.** `change_body()` preserves the prefix and
  refuses text that would become a planning line or drawer, pointing to the
  external editor. Otherwise the open Body would keep a stale copy, and the next
  save would write it a second time.
- **`[ More… ]`** joins the State/Priority row, and reads `[ More… ! ]` when the
  drawer has a problem. It opens a child menu:
  - `PROPERTIES [N]`, `[none]`, or `[!]` opens the editor.
  - `PLANNING`, when present, shows the line and opens the editor there.
- **Where the cursor lands:**

  | Task | Cursor |
  |---|---|
  | Healthy drawer | The `:PROPERTIES:` line |
  | No drawer | The planning line, else the heading; a drawer goes right below |
  | Drawer problem | The earliest problem (`OutlineEntry.problem_line`), after Continue |

- **Any drawer problem leaves the drawer text in Body**, unhidden. This includes
  a bad line in a closed drawer. Only the planning line stays out of Body.
- **Dirty workspace fields** get the same Save/Continue/Discard choice as the
  `[ Open in external editor ]` button.
- **Numbered fallback:** a new `m` action does the same, with a `[y/N]` prompt
  for a problem.

Known limit: any save rewrites a CRLF file with LF line endings. That predates
this work and is not addressed here. The boundary itself handles CRLF files.

The sections below are the design for the proper editor (Recommendation, Codex).
Where they assume a raw child screen ships with the Body split, this first
version replaces that plan for now.

## Before designing the screen

Recommendation (Codex): address these boundaries first; no new feature task
needs to finish before the design discussion.

1. **Confirm the edit range.** Reuse `OutlineEntry.drawer_span` and errors;
   identify planning-only, empty, absent, and malformed drawers. Add a workspace
   metadata/prose split without changing `TodoItem.body_lines` for other callers
   (Claude's earlier recommendation). `change_body()` must preserve the prefix.
2. **Choose the first release.** Keep `t0016.5.1`'s raw drawer screen as the
   minimum deliverable. Sketch the structured key/value screen alongside it,
   but treat implementing that screen as follow-up scope unless explicitly
   approved. Neither header-format support nor tag editing blocks the split.
3. **Agree on Apply versus Save.** Proposed default: child Apply stages one
   labeled `OrgBuffer` transaction and returns; Cancel discards its draft.
   Workspace Ctrl-S saves to disk. Preserve existing title/body drafts and
   stale-source, undo/redo, recovery, and dirty-exit protections.

## During the design session

Recommendation (Codex): settle these choices with concrete mockups before code.

| Decision | Proposed starting point |
|---|---|
| Compact layout | One row per field: key and value preview; scroll within the bounded child screen |
| Editing | Enter edits the selected value; explicit actions add, rename, or remove a field |
| Long values | A child value editor; previews never change stored text |
| Raw access | A clearly labeled Raw action alongside structured editing; malformed input opens raw repair |
| Repeated keys | Preserve ordered occurrences; never collapse them into a dictionary |
| Validation | Show a field-specific error and keep the draft; format adapter decides what is valid |
| Empty states | Distinguish no fields, an empty value, and deleting a field |
| Narrow/numbered UI | Same actions and draft semantics, with shorter previews and numbered selection |

Walk through no drawer, two ordinary fields, a long value, repeated keys, and a
malformed drawer. Decide keyboard/focus behavior, Apply/Cancel, and what happens
when switching between raw and structured drafts. Proposed default: switching
modes converts the same draft only when valid; otherwise stay in raw mode with
the error. Do not maintain two independently editable copies.

## Reuse boundary

Recommendation (Codex, building on Gemini's source-preservation proposal):

- **Generic UI:** ordered field occurrences, selection, value drafts, add/remove,
  and validation feedback. No Org delimiters, task IDs, or dependency policy.
- **Format adapter:** parse fields with source spans, validate names/values and
  duplicates, and generate bounded edits. Preserve unknown fields, spelling,
  order, and untouched source. Org syntax belongs in `orglib`; a later header
  adapter owns its own syntax, including continuation handling.
- **Host:** supplies the source region and commits adapter edits through its
  buffer. ortask owns `OrgBuffer`, file saving, and `ID`/`BLOCKER` policy;
  `textbuffer.py` stays format-neutral.

Do not implement a general serialization framework now. Design the field model
so a second adapter can preserve repeated keys and multiline values; implement
and validate an RFC-style header adapter only in a separately authorized task.

## Implementation and acceptance order

Recommendation (Codex):

1. **`t0016.5.1`:** implement the metadata/prose boundary and raw Properties child
   screen together. Create a drawer on first property insertion; remove its
   empty shell on explicit deletion. For malformed or misplaced drawers, show
   `Properties [!]`, keep suspect text visible, and require explicit repair;
   never guess a replacement range. Other drawers such as LOGBOOK stay in Body.
2. **Verify before proceeding:** temporary fixtures must prove Body cannot
   overwrite property edits, property edits preserve prose/planning/unknown
   fields, cancellation changes nothing, and apply/save/undo/reload preserve
   unrelated drafts. Cover absent/empty/malformed drawers, CRLF, narrow screens,
   and numbered fallback. The regression suite must pass before code is complete.
3. **`t0056.2`, then `t0056.3`:** add dependency navigation, then structured
   blocker edits over the same safe property boundary. Refresh summaries after
   edits. Property helpers preserve unrelated lines and reject ambiguous edits.
4. **Follow-up, if approved:** implement the generic key/value screen, retain
   raw access, then prove reuse with a second adapter. No new task IDs are
   allocated by this document; fetch shared task history before filing them.
