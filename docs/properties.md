# Property Drawers and Metadata in orti

**Status: proposed (`t0016.5`), not implemented.**

## Problem

When `t0016.1` defined the task body editor for `orti`, no ortask feature wrote
`:PROPERTIES:` drawers on tasks, so `TodoItem.body_lines` and
`tasks.change_body()` treated every line between a task heading and the next
heading as `Body`.

Now that `t0056` uses `:ID:` and `:BLOCKER:` in task `:PROPERTIES:` drawers,
including the raw drawer inside `Body` causes two problems:

1. **Workspace clutter:** In `orti`'s 20-row bounded workspace, a 4-line
   `:PROPERTIES: ... :END:` drawer fills the top of the `Body` textarea and
   pushes the task's actual prose out of view.
2. **Write collision:** Because the `Body` textarea holds a copy of the raw
   drawer lines, any structured edit to `:PROPERTIES:` (such as `t0056.3`
   adding or removing `:BLOCKER:`) would be overwritten when `Ctrl-S` applies
   `tasks.change_body()` from `Body`.

## Decisions (RobLa, 2026-10-30)

- **Hide raw `:PROPERTIES:` text by default:** The `Body` editor in `orti`
  shows and edits only the task's prose body, not its leading `:PROPERTIES:`
  drawer.
- **Keep raw drawer editing as a power-user feature in `orti`:** Users must
  still be able to view and edit the raw `:PROPERTIES: ... :END:` block inside
  `orti` without dropping to an external editor, either by unfolding an
  accordion-style section or by opening a child subscreen.
- **Place dependencies above `Body`:** Viewing and changing dependencies
  (`t0056.2`, `t0056.3`) is a normal workflow action, not a power-user feature.
  It belongs above `Body` with the task's primary metadata rather than buried
  at the bottom of the workspace below `Subtasks`.

Later the same day, RobLa asked Claude to record two more decisions, both
following Claude's recommendations:

- **Layout:** the compact primary row plus `More…` from `docs/dependencies.md`,
  "Compact metadata revision". So raw drawer access is a **child subscreen**
  opened from `Properties [N]` inside `More…`, not an accordion.
- **Planning lines:** a leading planning line (`SCHEDULED:`, `DEADLINE:`,
  `CLOSED:`) and the `:PROPERTIES:` drawer form one metadata block kept out of
  `Body`, whether or not a drawer follows the planning line. Planning is shown
  read-only in `More…`, and editing it stays in the external editor.

## Source Boundary and Persistence (Recommendation, Gemini)

`orglib.outline.parse_outline()` already locates each heading's valid leading
`:PROPERTIES:` block as `OutlineEntry.drawer_span` (immediately following the
heading or an optional `SCHEDULED:`/`DEADLINE:`/`CLOSED:` planning line).

- **Prose `Body` range:** Starts after `drawer_span.end_line` (when a valid
  leading drawer exists) and runs to the next Org heading. `tasks.change_body()`
  replaces only this prose range, leaving any leading planning line and
  `:PROPERTIES:` drawer byte-for-byte intact. Revised by the planning-line
  decision above: with no drawer, the range starts after a leading planning
  line instead.
- **Malformed drawers:** If `OutlineEntry.errors` reports an unterminated,
  duplicate, or misplaced `:PROPERTIES:` drawer, do not silently hide those
  lines; surface the error and leave the raw lines visible so the user can fix
  them.
- **Structured property helpers:** Helpers for `:ID:`, `:BLOCKER:`, and future
  properties operate strictly within `drawer_span`—updating or removing the
  matching `:KEY:` line in place while preserving unknown properties and order,
  creating a drawer when the first property is set, and removing the empty
  `:PROPERTIES:`/`:END:` shell when the last property is cleared.
- **Raw drawer editor:** Validates that the edited text is either a single
  well-formed `:PROPERTIES: ... :END:` block or empty (deleting the drawer),
  then stages the replacement through `OrgBuffer` so `Ctrl-S`, undo (`C-/`),
  redo (`C-r`), and dirty-exit checks work identically to other workspace edits.

## Open UI Choices

- **Resolved: subscreen (see Decisions).** **Accordion vs. subscreen for raw
  `:PROPERTIES:`:** Whether raw drawer access
  is an inline expandable row (e.g., `▸ Properties (2)` unfolding a compact
  `TextArea` in place) or a compact button/command that pushes a child view
  (similar to `v` View Options). Recommendation (Gemini): a child subscreen or
  a 1-line collapsed accordion header keeps the 20-row workspace from starving
  `Body`.
- **Direct tag editing:** How heading `:tags:` (`t0016.5`) sit alongside
  `State`, `Priority`, and `Dependencies` in the metadata area above `Body`.

## Review notes (Claude, 2026-10-30)

- **Scope.** Track this work as `t0016.5.1`, the prerequisite for `t0056.2`
  and `t0056.3`. Tag editing stays in the rest of `t0016.5`, so the dependency
  UI doesn't wait for it.
- **Accordion or subscreen.** Recommendation (Claude): a subscreen, opened
  from a `Properties [N]` control on the workspace's metadata row. The mockup
  is in `docs/dependencies.md`, "Earlier mockups". An accordion changes the
  workspace's height in place, which works against the 20-row bound and its
  fixed focus order. The bounded session already has a multi-line text input
  view (`menu.MultilineInputView`) for exactly this kind of child screen. The
  control reads `[none]` with no drawer and `[!]` when the drawer is
  malformed, in which case the raw lines also stay visible in `Body`, as
  above.
- **Keep the split out of the parser.** `TodoItem.body_lines` also feeds
  `ort show`, the insertion point for `add`, castabout's subtree notes
  (`change_subtree_state`), and the event log's body diff (`log.py`). Leave
  its meaning, the whole region up to the next heading, unchanged. Add a split
  used only by the workspace, which is `change_body()`'s only caller. One side
  effect to accept: the event log will record a property edit as a body
  change.
- **Planning lines (resolved; see Decisions).** The "Prose `Body` range" above skips a
  planning line only when a drawer follows it, so a task with just
  `DEADLINE: <...>` would keep that line in `Body`. Recommendation (Claude):
  treat the planning line plus the drawer as one metadata prefix kept out of
  `Body`. Show planning read-only on the summary line, for example
  `Deadline: <2026-11-02 Mon>`; editing it stays in the external editor.
- **Other drawers.** A `:LOGBOOK:` drawer, which Org writes for state-change
  logging, stays in `Body` for now. It is out of scope for `t0016.5.1`.

## Compact metadata alternative (Recommendation, Codex, 2026-10-30)

RobLa wants to limit above-body clutter while keeping blocked status prominent.
The proposed "Compact metadata revision" in `docs/dependencies.md` shares the
existing State/Priority row with dependency status and `More…`. Raw
`Properties [N]` moves into that menu and still opens a child editor. This
revises the always-visible Properties control in Claude's mockup; the source
boundary, validation, and body/drawer separation requirements stay the same.
RobLa adopted it on 2026-10-30 (see Decisions). It is not implemented yet, and
blocked status stays on the primary row, not in `More…`.
