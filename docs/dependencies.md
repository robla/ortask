# Dependencies

**Status: `t0056.1`–`t0056.4` implemented.**
`ort show` displays dependencies. The `orti` Dependencies screen opens from
the task workspace's top metadata row and supports navigation and explicit
blocker edits in both directions. Completing a blocked task asks first, and
completing it anyway removes the blockers ([Completion](#completion-t00564)). See
[interactive use](interactive.md#dependencies-in-the-task-ui-t00562),
[property syntax](format.md), and [CLI usage](ortask.md).

Codex proposed the original design on 2026-10-29 (commit `02c479d`).
Claude revised it the same day after a review
RobLa agreed with. The revisions: readable Org IDs, `t0023` first, structural
blocking off by default, `ort show` before the interactive UI, and a second look
at whether Org Edna is too niche. Labels below say whose each point is.

## Task-ID correction

Decision (RobLa, 2026-10-29 conversation): retain goodwidget's `t0054`,
"Prepare the repository for public release", and correct this branch's
independently allocated dependency task to `t0056`. Its subtasks move from
`t0054.1`–`t0054.4` to `t0056.1`–`t0056.4`, with their meanings and completion
states preserved. The archive-policy task, initially left as `t0055`, is now
`t0057` by RobLa's subsequent instruction (2026-10-29), reserving `t0055` for
a task filed on another machine. Earlier archive-policy references to `t0055`
in commits and LLM logs mean `t0057`; those historical records stay unchanged.

Earlier dependency commits `02c479d`, `c60cdb4`, `c999ac6`, and `a23f107`, and
their historical LLM-log entries, use the old `t0054` numbers. So did the
`Plan t0054: ...` commit-message example that `981afe8` added to `CLAUDE.md` and
`AGENTS.md`; the renumbering commit changed that example to `t0056`. In those
records, read dependency references as `t0056` and the corresponding subtasks.
Their original text and commit IDs remain unchanged. The renumbering only
corrects an ID collision: it does not redefine the public-release task, and it
is a separate commit from the merge of `goodwidget/main` that followed it.

## What Org offers

**Built into Org.** Every Emacs understands these, with no extra package
([manual](https://orgmode.org/manual/TODO-dependencies.html)):

- With `org-enforce-todo-dependencies` set, a parent can't become `DONE` while
  it has unfinished `TODO` children. The variable is off by default.
- An `ORDERED` property on a parent makes each child wait for the siblings
  above it. That also needs the same variable.
- `NOBLOCKING` exempts one entry. Separately, `org-enforce-todo-checkbox-dependencies`
  blocks a task that has unchecked checkboxes.

These rules only govern marking a task done. They never stop work from
starting. Org has no built-in way to say "task B waits for unrelated task A".

**Extensions.** Two Emacs packages add that. Both use the `BLOCKER` property,
but with incompatible syntax: a file written for one reports errors in the
other ([Voit](https://karl-voit.at/2020/10/01/org-depend-to-edna)).

| | [org-depend](https://orgmode.org/worg/org-contrib/org-depend.html) | [Org Edna](https://www.nongnu.org/org-edna-el/) |
|---|---|---|
| Where | `org-contrib` | [GNU ELPA](https://elpa.gnu.org/packages/org-edna.html), 1.1.2 (2024-03-31) |
| Standing | Its own page calls it a proof of concept, kept "as an example" | Written as org-depend's replacement; one maintainer |
| Blocker syntax | `:BLOCKER: id1 id2` or `previous-sibling` | Finders and conditions, e.g. `ids(id1 id2) !done?` |
| Targets | Org `:ID:` properties | Org `:ID:` properties via org-id, plus relative finders |

**Assessment (Claude).** Both extensions are niche. Edna is the maintained one
and the more capable, but nothing found shows it is *the* common way to handle
dependencies in Org, and no usage numbers were found. The only form every Org
user's Emacs honors is the built-in structural one. So ortask should treat
structure as the core, and explicit blockers as an interoperable extra rather
than something that must be Edna-shaped. (RobLa later chose Edna's syntax
alone; see "Explicit blockers".)

**Interchange and cycles (Gemini).** An Org outline is a tree, while bug
trackers are arbitrary directed graphs (multi-parent DAGs, accidental cross-team
loops, mutual "land together" links). ID-based `BLOCKER` properties let `.org`
carry any graph—cycles included—losslessly as an interchange format, while
`ortask` flags cycles on read and rejects new ones on edit.

## Proposal

### Structural rules (Recommendation, Codex; kept)

Derive parent/child and `ORDERED` relationships from the outline, and honor
`NOBLOCKING`. This needs no new syntax.

**Revision (Claude; RobLa agreed 2026-10-29):** structural rules count toward
"blocked" only when a setting turns them on, matching Emacs's off-by-default
variable. When they're off, a parent with open subtasks shows "N open subtasks",
not "blocked". Otherwise most parents in a real task file read as blocked.

### Explicit blockers

A blocker names its prerequisite by Org `:ID:`, using Org Edna's `ids(...)`
finder:

```org
** TODO t0001 Read session groups
:PROPERTIES:
:ID: ffmgr-t0001
:END:
** TODO t0002 Report mismatches
:PROPERTIES:
:BLOCKER: ids(ffmgr-t0001)
:END:
```

**Decision (RobLa, 2026-10-29 conversation):** use only Org Edna's syntax;
don't keep compatibility with org-depend. ortask reads `ids(...)` with an
optional `!done?`. Structured edits write `ids(...)` and preserve an existing
`!done?` condition. Anything else,
including org-depend's plain ID lists and Edna's other finders such as
`previous-sibling`, is kept verbatim and reported as an unsupported expression.
This supersedes Claude's earlier recommendation to read both forms and write
org-depend's, and returns to the Edna-only subset Codex first proposed. The
plain-list and `previous-sibling` support that `t0056.1` shipped was removed.

Rejected (Claude): putting `t0001` directly in `BLOCKER` with no `:ID:`. It
reads well, but no Emacs package can resolve it, so it would be a private ortask
extension.

### Org ID format

**Decision (RobLa, 2026-10-29):** Org IDs that ortask creates must be readable.

**Working default (Claude):** `<prefix>-<task id>`, e.g. `ortask-t0056` or
`ffmgr-tw26W24.1`. The prefix is the registry entry name when the file belongs
to a registered project, otherwise the basename of the task file's directory.
ortask writes the ID once, the first time a blocker needs it, and never
regenerates or rewrites it, even if the project is renamed or the task moves.
An existing `:ID:` of any form, UUIDs included, is reused verbatim. The heading
ID `tNNNN` stays ortask's own reference; `:ID:` only adds the globally unique
name Emacs needs. ortask checks uniqueness within the file only, so a collision
across files is possible and would be a `repair` finding later.

### Status

Each task is `ready`, `blocked`, or `unevaluated`, and the reason is shown
(Recommendation, Codex; kept). Missing or duplicate IDs, references to other
files, cycles, and unsupported expressions are `unevaluated` and never `ready`
(within-file cycles, duplicate `:ID:`s, and dangling targets are proposed
future `ort repair` findings — Gemini; not implemented in `t0056.1`).
Blocked tasks stay visible in every list.

A blocker is satisfied when its target's state is a done keyword, meaning one
to the right of `|` in the file's `#+TODO:` line, as in Emacs.

**Decision (RobLa, 2026-10-29):** `t0023` (declare `#+TODO:`) lands first.
Without that line, Emacs reads `MOOT` as plain heading text, so ortask and
Emacs would disagree about whether a `MOOT` prerequisite is finished.

**Working default (Claude), clarified in implementation (Codex):** `MOOT` and
deprecated `SUPERSEDED` satisfy blockers when declared terminal, like `DONE`.
Without a declaration, only `DONE` is terminal. This keeps undeclared legacy
states from silently disagreeing with the file's Org workflow.

### Editing and enforcement (Recommendation, Codex; kept)

- Edits are labeled OrgBuffer transactions, with the existing save, discard,
  undo/redo, recovery, and stale-source protections.
- Self-links and new cycles are rejected before the buffer changes.
  Structural relationships are never erased.
- Existing IDs, malformed properties, and unrelated prose are left alone:
  report problems, don't repair them implicitly.
- Every completion path goes through one domain check. An unmet blocker
  explains itself. Nothing auto-completes, and ordinary editing is never
  blocked.
- No new global hotkeys until they are reconciled with the command map.
- Out of scope: Lisp evaluation, `TRIGGER` actions, scheduling changes, and
  cross-file resolution.

### Completion (t0056.4)

**Decisions (RobLa, 2026-11-29, in conversation with Claude):**

- "I don't want hard dependency enforcement; maybe a warning/prompt if a
  dependency is seemingly going to be ignored."
- "MOOT should be checked; if a task being acted on seems to rely on a task
  marked MOOT, that deserves investigation/prompting."
- "I don't want to leave the resulting .org file in a state that Org
  wouldn't. Perhaps prompting for removing the dependency is in order?"

**Design (Recommendation, Claude; implemented 2026-11-29).** No completion
path leaves a file in a state that Org with Edna would refuse to produce.
Nothing is refused outright either: removing the blocker is always offered.

- **One check.** `ortasklib.dependencies.completion_check(text, ref, target)`
  is pure and never writes. It runs only on a move from an open state into a
  terminal one. `DONE` and `MOOT` are checked alike, because Edna blocks every
  done keyword. As in Edna, only the task's own `ids(...)` targets count;
  cycles further along are left to `ort show` and **Deps**.
- **Unmet blockers** are unfinished prerequisites, prerequisites that are not
  TODO headings, an undeclared `MOOT`, and IDs that resolve to nothing. Org
  would block these, so completing anyway removes them from `ids(...)` in the
  same edit. The property goes when it empties. The prerequisite's `:ID:`
  stays. There is no "keep the blocker and complete" choice.
- **Abandoned prerequisites** are `MOOT` or `SUPERSEDED`. Org counts them
  done, so they satisfy the blocker, but a task that relied on them deserves a
  look. You can remove them, keep them, or open them.
- **Problems** are an unsupported `BLOCKER` expression, a duplicate `BLOCKER`
  property, a duplicate target ID, or an unusable keyword declaration. They
  stop the change until fixed, because ortask cannot tell what Org would do.
  Malformed values are never rewritten.
- **Structural rules** stay informational: open subtasks add a one-line note.
  Offering `:NOBLOCKING:` waits for the structural setting.

| Path | Unmet blockers | Abandoned only |
|---|---|---|
| `ort done` at a terminal | `[r]` remove and complete, `[c]` cancel (default) | `[r]` remove, `[k]` keep, `[c]` cancel |
| `ort done` without a terminal | exit 2, unchanged | warn on stderr, keep, complete |
| `ort done --remove-blockers` | remove and complete | warn, keep, complete |
| orti task-list toggle, numbered `d` | Remove, Open, Cancel (default) | Remove, Keep, Open, Cancel |
| orti workspace State | prompt when selecting a terminal state | same |

In orti, the removal and the state change are one buffer transaction, so a
single `C-/` undoes both while the edit is buffered. The workspace holds its
decision in the draft and rechecks it before applying and saving the fields.
`ort done` records removed IDs in the event log as
`detail.removed_blockers`.

**Unverified (Claude):** what Edna does with an `ids(...)` target that does not
resolve. ortask treats it as unmet, so the choices are to remove it or cancel.
If Edna turns out not to block, a Keep choice could be added there.

## Mockups for Dependency Editing in orti

**Decisions (RobLa, 2026-10-30):**

- Reopen `t0056.2` and make it depend on `t0016.5` ([docs/properties.md](properties.md)).
- Viewing and changing dependencies is not a power-user feature: place the
  dependencies control **above `Body`** (with the primary task metadata) rather
  than at the bottom of the workspace below `Subtasks`.
- `t0056.2` may remain read-only (status and navigation), but its layout and
  interaction model must be designed so that extending it to a read-write
  interface in `t0056.3` is straightforward rather than a second UI redesign.
- Hide raw `:PROPERTIES:` drawer lines from `Body` by default; keep raw drawer
  viewing/editing in `orti` as a power-user feature via an accordion-style
  unfold or a subscreen ([docs/properties.md](properties.md)).

Before re-implementing `t0056.2` and building `t0056.3`, prepare concrete text
mockups in this section covering:

1. **Placement above `Body` within the 20-row ceiling:** How `Dependencies`
   sits alongside `State`, `Priority`, `Title`, and `Tags` without starving the
   prose `Body` viewport when `Subtasks` is also present.
2. **Zero-dependency state:** How a task with no blockers or dependents renders
   compactly (e.g., on a single metadata line) while still offering a clear
   affordance to add a blocker (`t0056.3`).
3. **Editing vs. navigating (`t0056.2` + `t0056.3`):** How a user adds or
   removes `ids(...)` prerequisites, jumps to a prerequisite or dependent task,
   and resolves `unevaluated` error reasons without getting trapped in a
   read-only list inside the `Edit tNNNN` workspace.
4. **Coexistence with `t0016.5` raw drawer access:** How the structured
   dependency UI and the collapsed power-user `:PROPERTIES:` control (accordion
   or subscreen) stay synchronized and refresh in place on `Ctrl-S`.

### Earlier mockups (Recommendation, Claude, 2026-10-30)

Superseded for the layout by RobLa's choice of the compact row below. The
child-screen model here (the Dependencies screen with its `WAITS`, `NEEDED`,
and `PROBLEM` rows, and the add/remove plan for `t0056.3`) still applies.

Codex proposes a smaller primary row below, under "Compact metadata revision".
These earlier mockups retain Claude's attribution and the child-screen design.

The idea in one sentence: one extra metadata row holds two compact controls,
`Dependencies [...]` and `Properties [...]`, and each opens its own child
screen. Lists and editing live in those screens, never inside the workspace,
so the workspace keeps its fields-only shape and `Body` gets the rows back.

**1. Placement (80 columns, 20 rows).** Task `t0003` from
`docs/example-tasks.org`:

```text
Edit t0003                                File: ~/src/ortask/docs/example-tasks.org
Tags: none · Subtasks: 0 · Line: 15
 State [TODO]       Priority [none]
 Dependencies [blocked by t0002]          Properties [2]
Title
Write the summary
Body
This task waits for t0002.  "ortask.py show t0003" and "ortask.py -i"
report it as blocked until t0002 is DONE.  The BLOCKER line uses the
syntax of the Emacs package Org Edna.

Subtasks
  (none)
[ Open in external editor ]
↑↓←→ fields · Enter edit/open · Ctrl-S save · C-g help · Esc back
```

Compared with the prototype, this adds one row and removes five: the
Dependencies label, its three-row list, and the four drawer lines that filled
`Body`. With five subtasks, `Body` still keeps at least three rows.

The `Dependencies` control summarizes in a fixed vocabulary, truncated to fit:

| Situation | Control text |
|---|---|
| unfinished prerequisites | `[blocked by t0002]`, `[blocked by t0002 +2]` |
| prerequisites all done | `[ready · after t0002]` |
| only dependents | `[needed by t0004]` |
| nothing | `[none]` |
| unevaluated | `[? 1 problem]` |

`Properties [2]` counts the leading drawer's properties: `[none]` when there
is no drawer, and `[!]` when the drawer is malformed (see `docs/properties.md`).

**2. Zero dependencies.** The row stays, reading
`Dependencies [none]   Properties [none]`. Because it shares the row with
`Properties`, keeping the affordance costs nothing extra. Enter opens the
Dependencies screen, which in `t0056.3` offers the add row.

**3. Navigating and editing: the Dependencies screen.** Enter on the control
pushes an ordinary bounded list view (`MenuView`), the same machinery as the
task list, so navigation is the familiar highlight bar and nothing gets
trapped inside the workspace:

```text
Dependencies of t0003                     File: ~/src/ortask/docs/example-tasks.org
blocked · 1 unfinished prerequisite
▶  1  WAITS   TODO t0002 Collect the raw notes
   2  NEEDED  TODO t0004 Publish the summary
↑↓/jk · ↵ open task · C-g help · Esc/b/q back
```

- `WAITS` rows are prerequisites, and `NEEDED` rows are dependents. Enter
  opens that task's workspace; Back returns here, then to `t0003`'s workspace
  with its drafts intact.
- There are no "reason" rows for a blocked task: the unfinished `WAITS` rows
  are the reason. A `PROBLEM` row appears only for an `unevaluated` cause:

  ```text
  Dependencies of t0005
  ? cannot be evaluated
  ▶  1  PROBLEM  BLOCKER ids(example-t9999): no heading in this file has that ID
  ↑↓/jk · ↵ fix in Properties · C-g help · Esc/b/q back
  ```

  Enter on a `PROBLEM` row opens the raw Properties screen with the cursor on
  the offending line, so every problem has a way out without leaving `orti`.
- `t0056.3` adds editing to this same screen without changing its layout:
  a last row `ADD  + Add a prerequisite…` and `a` both open a picker of this
  file's tasks, leaving out the task itself and any task that would create a
  cycle. `d` on a `WAITS` row removes that ID from `ids(...)`. Each change is
  one labeled `OrgBuffer` transaction (`C-/` undoes), and picking a task
  without an `:ID:` gives it a readable one first. The instruction line
  becomes `↵ open · a add · d remove · C-g help · Esc back`.

**4. Coexistence with the raw drawer.** `Properties [2]` opens a child
screen holding just the drawer text (see `docs/properties.md`), with Ctrl-S to
apply and Esc to cancel. Both child screens write to the `OrgBuffer`
directly, as task-list edits do, rather than into the workspace's field
drafts. `Body` holds prose only, so applying `Body` can never overwrite a
property change. When either screen closes, the workspace recomputes both
controls from the buffer, so they always agree. `Ctrl-S` in the workspace
then saves everything, as it already saves buffered task-list edits.

### Getting there without an awful interim (Recommendation, Claude)

Each step below should ship only as a complete, usable UI:

0. **Done (Claude, 2026-10-30).** Before pushing, withdraw the prototype's
   workspace viewport. The
   bottom-of-workspace list from `fbda063` is in commits that haven't reached
   `goodwidget` yet. Removing it returns the workspace to its earlier shape.
   Keep the parts that the design above reuses: the task-list `[blocked]`/`[?]`
   markers, the numbered fallback's block, and `dependencies_by_line()`.
1. **`t0016.5.1`:** `Body` shows prose only, and the `Properties` control and
   raw screen ship *in the same change*, so raw drawer editing never
   disappears from `orti`. This is worth having on its own: this repository's
   `tasks.org` already has drawers. Revised (RobLa, 2026-11-01): the Body split
   shipped with Properties opening the external editor; the proper editor is
   still to come. See [docs/properties.md](properties.md).
2. **`t0056.2`:** the `Dependencies` control and its read-only screen.
3. **`t0056.3`:** `a`/`d` and the add row in that screen. `PROBLEM` rows open
   the Properties screen.

## Compact metadata revision (Recommendation, Codex, 2026-10-30)

**Historical layout proposal.** RobLa subsequently approved the flat metadata
row in [the roadmap](roadmap.md#open-questions). The shipped screen uses a
direct Properties control beside Dependencies. The child-screen design below
still provides context for blocker editing.


**Direction (RobLa, 2026-10-30 conversation):** avoid clutter above the body as
orti grows more editable metadata, while making a task blocked by another task
very visible above the fold.

**Decision (RobLa, 2026-10-30 conversation):** adopt this layout, one primary
row plus `More…`, over Claude's two-row mockup. RobLa asked Claude to record
this, after Claude recommended it in its review of Gemini's plan. It is not
implemented yet. It revises Claude's extra-row mockup above; its child-screen
navigation and editing model remain useful.

### One primary control row

Recommendation (Codex): share the existing State/Priority row with a dependency
control and a `More…` action. Do not add a permanently visible form row for each
new metadata field. Keep the current title/body arrangement and initial title
focus. A blocked task could open like this (within the 20-row ceiling):

```text
Edit t0003                                      File: ~/project/tasks.org
Tags: report · Subtasks: 2 · Line: 15
State [TODO]  Priority [B]  [BLOCKED: t0002 +1]  [More…]
Title
Write the summary
Body
Summarize the results after the source material is ready.
The body starts with prose, not the property drawer.

Subtasks
  TODO t0003.1 Check figures
  TODO t0003.2 Review wording
[ Open in external editor ]
↑↓←→ fields · Enter edit/open · Ctrl-S save · C-g help · Esc back
```

The mockup describes a height budget, not a demand to reserve empty rows:
metadata controls use one row, and dependency count never expands that row
into a list. Keep at least three visible prose rows when subtasks are present;
allow the body to use spare height. Long titles and existing summary text
must not cause the dependency label to wrap into extra metadata rows.

Recommendation (Codex): `More…` opens a normal child menu for secondary
metadata, initially including `Properties [N]` (or `[!]`), and later tags and
other supported fields. Opening Properties then uses the raw drawer subscreen
from `docs/properties.md`. Do not imply that future fields are already editable.
New complex fields should normally get child editors reached here; promoting a
field into the primary row should require a demonstrated need for persistent
visibility. This is a revision to Claude's always-visible Properties control,
not removal of raw drawer access.

### Status that stays visible

Recommendation (Codex): use text and emphasis, not color alone, for the
primary dependency control:

| Condition | Primary control | Meaning on activation |
|---|---|---|
| Known unfinished prerequisites | `[BLOCKED: t0002 +1]` | Open Dependencies, focused on an unfinished prerequisite |
| Evaluation problem | `[? CHECK DEPENDENCIES]` | Open Dependencies, focused on the first problem |
| Explicit prerequisites all satisfied | `[Dependencies: ready]` | Open prerequisites and dependents |
| Only reverse dependents | `[Needed by 2]` | Open Dependencies, focused on dependents |
| No relationships | `[Dependencies: none]` | Open the empty Dependencies screen |

`+1` means one additional unfinished prerequisite. Use a prominent warning
style for `BLOCKED` and a distinct warning for uncertain status; ready/empty
controls remain quiet. Keep completion state and dependency status separate:
`TODO` does not become a new `BLOCKED` Org keyword. With both known blockers
and an evaluation problem, show `[BLOCKED 2 · ?]`; the child screen explains
both, while the resolver's status remains `unevaluated`.

On narrow terminals, shorten the dependency control to `[BLOCKED 2]` or
`[BLOCKED 2 ?]`, then move Priority into `More…` if necessary. Keep State,
blocked/uncertain status, and access to `More…` visible on the primary row.
Do not hide the warning in the overflow menu or let it scroll away with Body.
At unsupported widths use the existing minimum-size/fallback behavior rather
than adding a stack of metadata rows. The numbered fallback prints the same
blocked/uncertain summary before the body and offers numbered actions.

The task list should likewise keep a textual blocked/uncertain marker visible
when truncating titles. A task without dependencies needs no list badge. These
are proposed presentation refinements; current dim prototype markers are not
claimed to meet this prominence requirement yet.

### Details and editing without expanding the workspace

Recommendation (Codex): keep Claude's bounded Dependencies child screen for
prerequisites, reverse dependents, and evaluation problems. Enter on a related
task opens it; Back restores the originating workspace and drafts. Show which
prerequisites are satisfied as well as which still block. A problem row opens
raw Properties at the relevant entry where possible; file-wide or missing-ID
problems explain the manual correction instead of promising a nonexistent
property line to edit.

`t0056.2` provides that complete read-only path and a clear empty-state message.
`t0056.3` adds the visible `+ Add a prerequisite…` row and add/remove actions to
this same screen, not a second form above Body. On an empty task, activation
of `Dependencies: none` leads directly to that add affordance once editing
ships. Unsupported expressions remain verbatim and lead to Properties;
structured edits must not silently replace them. Keep the existing proposed
ID creation, cycle checks, undo/save, and stale-source protections.

Metadata summaries and dependency status refresh from the shared buffer after
child edits, undo/redo, and reload. Preserve unrelated title/body drafts when
visiting child screens; the drawer/body separation in `t0016.5.1` prevents a
later Body save from restoring stale properties. Retain Claude's staged
sequence above, substituting this primary row and More menu for the extra row.
No completion enforcement is added by either UI stage (`t0056.4` remains open).

### Review and acceptance before implementation

Recommendation (Codex): review this layout before rebuilding `t0056.2`.
Mockup checks should cover empty, ready, blocked, uncertain, and mixed status;
long titles; many dependencies and subtasks; 80-column and narrow layouts;
visible body prose; keyboard and numbered navigation; and preserved drafts.
Editing checks additionally cover add/remove, raw/structured synchronization,
undo/redo, and malformed drawers. Require the regression suite to pass before
calling any subsequent code change complete. This documentation change neither
withdraws the prototype nor implements new controls, fields, or enforcement.

## Stages

1. **`t0056.1` (implemented):** parse property drawers and ancestor context with source
   spans (syntax in `orglib`, semantics in `ortasklib`), add a pure resolver,
   and show a read-only Dependencies section in `ort show`. Needs `t0023`.
   Revision (Claude; RobLa agreed 2026-10-29): `show` comes first because it is
   useful outside the TUI and testable without a PTY.
2. **`t0056.2` (implemented):** task-list status and a compact Dependencies
   control above Body, with navigation in both directions and a numbered
   fallback. The control shares the flat row with State, Priority, and
   Properties, as RobLa approved in the roadmap.
3. **`t0056.3` (implemented):** add and remove explicit `ids(...)` blockers in
   the Dependencies screen, creating `:ID:` as needed. See the
   [editing controls](interactive.md#edit-blockers).
4. **`t0056.4` (implemented):** completion checks that ask before ignoring
   a blocker, per [Completion](#completion-t00564).

`t0016.5.1` ([docs/properties.md](properties.md)) is now a prerequisite for `t0056.2`
and `t0056.3`. Revision (Claude, 2026-10-30): the prerequisite is the drawer
split alone, not all of `t0016.5`, which also covers tag editing. Shared seams, not prerequisites: `t0028`/`t0029` (source-backed
regions and edit conformance).

## Open decisions

- **Structural setting:** its name and where it lives, e.g. `ortask.ini` or a
  per-file property. `t0056.1` ships with structure informational only in
  `ort show`; the pure resolver accepts an explicit opt-in for future callers.
- **Enforcement:** resolved by RobLa on 2026-11-29; see
  [Completion](#completion-t00564). Still open: Edna's handling of an
  unresolved `ids(...)` target.
  - Answer (RobLa):
  - Recommendation (Claude): test it in Emacs with org-edna 1.1.2 before
    adding a Keep choice for missing IDs. Until then, treat them as unmet.

## When it ships

Move the shipped contract into `docs/format.md` (properties and examples),
`docs/interactive.md` (presentation and editing), `docs/ortask.md` and
`README.org` (`show`, enforcement scope), `docs/architecture.md`/`docs/orglib.md`
(property parsing vs. resolution), `docs/testing.md`, and `docs/config.md` if a
setting is added. Then cut this document down to the remaining rationale.
