# ORTI(1)

## NAME

orti, ortask.py -i - interactive inline terminal UI for local Org task files

## SYNOPSIS

```
orti [--file FILE] [list [--todo | --done | --all]]
ortask.py -i | --interactive [--file FILE] [list [--todo | --done | --all]]
orti --version
```

## DESCRIPTION

**orti** (`alias orti='ortask.py -i'` in `misc/ortask.func.sh`) opens a bounded
inline terminal UI over the local Org task file resolved by **ortask.py**. It
uses the same file-discovery ladder as other `ortask.py` commands (`--file`,
`ORTASK_FILE`, upward walk for dedicated and compatibility task filenames, then
one unambiguous local `*.org` file; see [ortask(1)](ortask.md#global-options))
and does not consult the project registry.

When `prompt_toolkit` is installed and both standard input and standard output
are terminals, `orti` runs in **highlight-bar mode**: a 20-row inline region
(`full_screen=False`) that repaints in place as views push and pop on a stack,
preserving terminal scrollback. Every view pins `File: ~/path/to/tasks.org`
right-aligned on the title line, dropping that right-hand label whole on narrow
terminals rather than truncating the title on the left. Transient notices and
warnings replace the footer hint for about two seconds; controlled exits retain
one final bounded frame with a factual outcome (`No changes to tasks.org`,
`Saved changes to tasks.org`, or `Discarded changes to tasks.org`).

From the task list, `Enter` opens a task's workspace for editing its state,
priority, title, and body, with child screens for dependencies and
properties. Comments unfold beneath the description and subtasks in the
same scrolling document.

By default `orti` starts on open (`TODO`) tasks, matching `ortask.py list`.
Passing `list --all` or `list --done` seeds the initial visibility filter.
Edits stay in an in-memory file buffer mirrored to a `#<file>#` crash-recovery
file until explicitly saved, and writes touch only changed lines.

The project navigator (`projmgr.py -i` / `ptui`) embeds the same task views and
keybindings when opening a project's task file; see [ptui](ptui.md). When
`prompt_toolkit` is unavailable or standard streams are redirected, `orti`
automatically falls back to a line-oriented numbered menu (see
[NUMBERED FALLBACK](#numbered-fallback)).

## GLOBAL KEYS

Views form a stack. Outside an active text-editing field or external editor,
these keys work across highlight-bar views:

| Key | Action |
|---|---|
| `Esc`, `b`, `q` | Pop one view. Inside an editing field, `b` and `q` insert text while `Esc` returns to field navigation first. At the root task list, requests exit through the dirty-state check. |
| `C-x` | Request immediate application exit from any view or active field without unwinding the stack. Exits at once if clean; if any workspace draft or file buffer is dirty, asks `Save modified file? Y Yes \| N No \| ^C Cancel` in the footer. |
| `C-s` (`Ctrl-S`) | Atomically save the buffered Org file to disk (applying and validating active Task Workspace fields first). |
| `C-/` (`C-_`) | Undo one buffered file transaction. |
| `C-r` | Redo one undone buffered file transaction. |
| `C-g` | Open or close contextual command help for the current view (`Esc`, `b`, `q`, or `Enter` also closes help). `Up` / `Down`, `j` / `k`, and `PgUp` / `PgDn` scroll help that does not fit. |

During a `C-x` dirty-exit prompt, `Y` validates active drafts and preflights
the file before saving, `N` discards buffered edits and removes the `#<file>#`
auto-save, `C-c` cancels and restores the normal footer, and other keys
(including repeated `C-x`) are ignored. Save failures or conflicts dismiss the
prompt and keep `orti` open with all unsaved work intact.

## VIEWS

### Task List

The root view displays tasks in Org source order, initially collapsed to
top-level tasks. Unselected rows color the state label (`TODO` yellow, `DONE`
green); the highlighted row (`▶`) becomes a solid bar in the task's state color
(gold for `TODO`, green for `DONE`, gray for other states) with disclosure
triangles (`▸` collapsed, `▾` expanded) on parents with visible children.

Tasks display their stable ID (`t0001`, `tw26W24`). A task heading without an
ID displays its transient 1-based line selector (`l42`) until its first edit
assigns a `tb-` timestamp ID; clashing duplicate IDs display as `t0060!l42`
(see [identifiers](identifiers.md)). Open tasks with explicit Org Edna
`:BLOCKER:` dependencies show a dim `[blocked]` or `[?]` (unevaluated) suffix
after the title. Ready tasks and finished tasks show no suffix: finished work
cannot be waiting on anything. Open subtasks and `ORDERED` siblings do not add
a suffix.

The footer always displays the active visibility and sort state as compact
`key:value` tokens (for example `C-t:TODO · s:file` or `C-t:DONE+ · s:prio↓`).

| Key | Action |
|---|---|
| `Up` / `Down`, `j` / `k` | Move the highlight (wraps; keeps one context row above and below when scrolling). |
| `Tab` | Expand or collapse the highlighted task's direct children. |
| `Shift-Tab` | Expand every subtree, or collapse back to the top-level overview. |
| `Right` | Expand a collapsed parent; when nothing remains to expand, open the Task Workspace. |
| `Left` | Collapse an expanded parent, else move to its parent task, else leave the task list (returning to `ptui` or exiting `orti`). |
| `Enter` | Open the highlighted task's Task Workspace. |
| `Shift-Right` / `Shift-Left` | Cycle the highlighted task through `TODO` ↔ `DONE` (checking `BLOCKER` dependencies first; see [Completing a Blocked Task](#completing-a-blocked-task)). The task stays listed and highlighted even if it no longer matches the filter. |
| `Shift-Up` / `Shift-Down` | Raise or lower priority (`none -> C -> B -> A`, stopping at both ends). Highlight stays anchored to the task if Priority sort reorders siblings. |
| `p` | Open an explicit `A` / `B` / `C` / `none` priority picker. |
| `a` | Prompt for a title and stage a new top-level `TODO` task at the end of `* Tasks` (`Enter` stages, `Esc` cancels). Allocates the next free ID across the file and archive, records `CREATED`, `CREATED_TZ`, and `REPORTER` properties, highlights the new task, and switches a `DONE+` filter to `TODO`. Refuses prose files without `* Tasks` (bootstraps only empty dedicated task files). |
| `C-t` | Cycle the visibility filter: `all -> TODO -> DONE+` (`DONE+` matches `DONE`, `MOOT`, and `SUPERSEDED`). Non-matching ancestors of matching descendants stay visible in place to preserve tree structure. A task whose state changes stays listed until the filter changes or the list is reopened. |
| `s` | Cycle sibling-preserving sort: `File -> Priority -> Title`. Sorts only within each sibling group depth-first, with source order as tie-breaker, so children remain under their parents. |
| `r` | Open the highlighted task's [roadmap](#goal-roadmap). |
| `v` | Open the [Filter and Sort](#filter-and-sort) screen. |
| `e` | Flush any buffered edits to disk, open `$VISUAL` or `$EDITOR` at the highlighted task's heading line, and reload the file on return. |

### Task Workspace

Selecting a task opens an inline editor over the buffered Org file:

```text
Edit t0001.2                                        File: ~/project/tasks.org
Tags: promo · Subtasks: 2 · Line: 18

 State [TODO]  Priority [B]  [ Deps ready ]  [ Properties (3) ]
▶ Title: Publish the announcement
  Reported by alex · 2026-12-10 09:15
  Description:
  https://example.com/publish

  Subtasks
  TODO    t0001.2.1 Record the published URL
  DONE    t0001.2.2 Check the announcement

  ▸ Comments (2)  hubot, octocat

↑↓/Tab navigate · Enter edit title · Ctrl-S save · Esc back
```

The title stays above the document. When available, the reporter, filing
time and GitHub issue appear directly below the title in the same bold blue
as the comment headers. The summary shows tags, any leading planning line
(`DEADLINE:`, `SCHEDULED:`,
`CLOSED:`) read-only, total descendant subtask count, and 1-based heading line.
With no subtasks, only the summary count appears.

The workspace separates **navigation mode** from **edit mode** so moving across
fields never mutates text accidentally:

- **Navigation mode** starts on `Title`. The footer shows the action for the
  selected field. Use the arrows or `Tab` and `Shift-Tab` to move among
  controls, the title, the description, each subtask, the Comments heading
  and each visible reply. A long field scrolls with the arrows until its
  edge is visible. Tab skips the rest of the field.

    - Press `Enter` on `Description:` to edit the prose, then `Esc` to finish.
      The discussion keeps its fold state.
    - `Enter` on `State`, `Priority` or `Title` starts editing that field.
    - `Enter` on `Deps`, `Properties` or a subtask opens its workspace
      and preserves the parent draft.
    - `Space` or `Enter` toggles [Comments](#comments) or a selected reply.
    - `r` opens the [roadmap](#goal-roadmap) for this task or the selected subtask.
    - `e` opens `$VISUAL` or `$EDITOR` at the task heading, or at the
      `:PROPERTIES:` drawer / planning line when `[ Properties (N) ]` is
      focused. If workspace drafts are dirty, `orti` first offers `Save`,
      `Continue Editing` (default), or `Discard`.

- **Edit mode:**

    - `State` and `Priority`: `Left` / `Right` change the value (`State` cycles
      `TODO`, `DONE`, `MOOT`, keeping deprecated `SUPERSEDED` visible until
      changed; `Priority` moves along `none -> C -> B -> A` without wrapping).
      `Enter` or `Esc` finishes.
    - `Title`: single-line text editing without wrapping; `Enter` or `Esc`
      returns to navigation.
    - `Description`: multi-line prose editing (`Enter` inserts a newline; `Esc`
      returns to navigation). Long lines wrap for display only; the Org file
      retains exact typed line breaks. Leading planning lines and healthy
      `:PROPERTIES:` drawers are excluded from `Description`, and `Description` refuses text
      that would synthesize either. When a body consists solely of a
      fixed-width `: ` block (such as an imported GitHub issue description),
      `Description` hides the leading `: ` delimiters while viewing and editing and
      restores them when staged so `ort pull` and `ort push` round-trip.

Unapplied workspace field edits display `TASK EDITED` in the footer. `Ctrl-S`
validates and applies `State`, `Priority`, `Title`, and `Description` to the buffer,
atomically writes the entire Org file (including any earlier buffered list or
child-screen transactions), removes `#<file>#`, resets undo histories, and
keeps the workspace open at the new clean baseline. Pressing `Esc`, `b`, or `q`
from navigation returns immediately when clean, or offers `Save and Return`,
`Continue Editing` (default), and `Discard and Return` (which reverts only the
workspace's unapplied field drafts, leaving earlier buffered transactions
intact).

### Comments

`▸ Comments (N)` lists the authors. Press `Space` or `Enter` to unfold the
discussion and local notes beneath that heading. The cursor stays on the
heading. Move down to read replies or up to reread the description. The
workspace can grow to the terminal height. The description includes draft
edits and hides Org fixed-width `: ` prefixes. `ort show` uses the same
comment headers.

```text
 State [TODO]  Priority [none]  [ Deps none ]  [ Properties (3) ]
  Title: Quantity delimiter: Asterisk or colon?
  Reported by robla · 2021-06-06 23:42 · electorama/abif#3
  Description:
  The original description, wrapped to the terminal.

  Subtasks
  TODO    t0003.1 Decide

  ▾ Comments (3)   + expand all · - collapse all

▶ ▾ hubot · 2026-11-04 10:02
    First comment, full text, wrapped.

  ▸ octocat · 2026-11-05 08:40 · "Still happens on 2.1 when…"

  ▾ alex · 2026-12-11 14:20 (local, not posted)
    Reproduced locally.

  ── Local notes ──────────────────────────────────────────────
    Check file-descriptor cleanup first.
↑↓/Tab navigate · Space collapse comment 1/3 · +/- all · a add · Ctrl-S save · Esc back
```

- Every comment starts expanded. Folds last for the session, and folding or
  adding a comment keeps it in view.
- `▶` marks the selected heading. Comment text and blank lines are skipped.
  Press `-`, select a reply with the arrows, then press `Space` to read it.
  The footer shows the selected reply number even when its heading scrolls
  out of view.
- Folded comments retain a one-line preview. When every comment is folded, a
  summary line reports total and per-author counts (for example
  `── 3 comments: hubot, octocat (2) (+ to unfold all)`).
- Comments without a `:SOURCE_ID:` property are labeled `(local, not posted)`.
  A task's `Local notes` child heading renders in its own trailing section and
  is never synced to GitHub.

| Key | Action |
|---|---|
| `Up` / `Down`, `j` / `k` | Select the previous or next field. Scroll within an oversized field first. |
| `PgDn` / `PgUp` | Page through long text or move to a field about a page away. |
| `Home` / `End` | Select Description or the final visible target in the document. |
| `n` / `p` | Select the next or previous comment, scrolling as needed. |
| `Tab`, `Shift-Tab` | Move directly to the next or previous field, even in a long reply. |
| `Space`, `Enter` | Toggle the selected comment. On the Comments heading, fold the section and keep individual fold choices. |
| `+` / `-` | Expand or collapse every comment. |
| `a` | Open a multi-line input; `Ctrl-S` stages a new attributed comment under the task's `Comments` heading in `OrgBuffer` (`Esc` cancels). |
| `e` | Open `$VISUAL` or `$EDITOR` at the current comment's heading line (or at the task heading when the cursor is outside a comment). |
| `q`, `Esc` | Leave the task workspace from navigation, with the usual prompt for unsaved edits. |

`C-s` saves as everywhere (see [GLOBAL KEYS](#global-keys)); an added comment
stays staged until saved.

### Dependencies and Roadmap

`[ Deps <status> ]` reports `none`, `ready`, `blocked`, `unevaluated`, or
`blocked ?` (both an unfinished prerequisite and an evaluation problem), cached
from the current in-memory buffer text. Activating it opens `Dependencies: <id>`,
listing evaluation problems, prerequisites, and reverse dependents. `Enter`
opens a related task's workspace (or opens `Properties` on a `BLOCKER` problem
row), preserving the originating workspace's drafts on return.

#### Editing Blockers

- Press `a` (or select `+ Add a prerequisite…`) to stage a prerequisite for the
  current task, or `b` to stage a task that depends on the current one.
- Type any substring of a task ID or title in the picker to filter candidates,
  move with `Up` / `Down`, and press `Enter` to stage the Org Edna `ids(...)`
  `:BLOCKER:` edit (`Esc` cancels). The picker excludes self-links, existing
  links in the same direction, and links that would create a cycle.
- Press `d` on a prerequisite or dependent row to stage its removal.
- If a linked prerequisite lacks an Org `:ID:` property, `orti` generates a
  readable `<prefix>-<task-id>` `:ID:` in the same buffer transaction without
  rewriting existing `:ID:` values. A prerequisite without an Org `:ID:` must
  have a unique task ID before it can be linked.

#### Goal Roadmap

Press `r` in the Task List, in Task Workspace navigation, or in `Dependencies`
to open `Roadmap: <id>` for the highlighted or open task (or the workspace's
selected subtask). Press `r` again to switch between that task and every open
`:goal:` task in the file. The roadmap shows one valid work
order for the task's unfinished explicit prerequisites and subtasks from the
current buffer (including unsaved blocker edits). `Enter` opens the highlighted
step's Task Workspace; cycles or unresolved `:ID:` references render an
incomplete roadmap with warnings. See [ortask(1)](ortask.md#roadmap).

#### Completing a Blocked Task

Moving a task into `DONE` or `MOOT` (via `Shift-Right` in the Task List,
`State` in the Task Workspace, or `d` in the numbered fallback) checks its
`BLOCKER` prerequisites against the active buffer:

- **Unfinished or missing prerequisites:** a bounded prompt lists the unmet
  blockers and offers `REMOVE` (drop the unmet IDs from `ids(...)` and change
  state in one transaction), `OPEN` (open the prerequisite's workspace), or
  `CANCEL` (default; leave state unchanged).
- **`MOOT` prerequisites:** also offers `KEEP`, because Org treats declared
  `MOOT` keywords as satisfied.
- **Malformed `BLOCKER` expressions:** refuse the state change until repaired.

In the Task Workspace, the choice is held with the field drafts and rechecked
on `Ctrl-S`. See [dependencies](dependencies.md#completion-t00564).

### Properties

Activating `[ Properties (N) ]` opens a flat key/value list for the task's
leading `:PROPERTIES:` drawer:

| Key | Action |
|---|---|
| `Enter` | Edit the highlighted property's value (`Enter` stages; empty values allowed; `Esc` cancels). |
| `a` | Prompt for a new property name and value, staging the addition. |
| `r` | Rename the highlighted property key. |
| `d` | Delete the highlighted property. |
| `e` | Open `$VISUAL` or `$EDITOR` at the highlighted property line. |

Each change stages immediately as an `OrgBuffer` transaction (`C-/` undoes,
`C-r` redoes, `Ctrl-S` saves the file, and `Esc` returns to the workspace with
staged edits intact). If the leading drawer is malformed, the control displays
`[ Properties ! ]`, raw drawer lines remain visible in `Description`, and activating
the control confirms before opening the external editor at the problem line.
See [properties](properties.md).

### Filter and Sort

Pressing `v` in the Task List opens a live choice screen over session-only
presentation axes:

```text
Filter and sort: project tasks                      File: ~/project/tasks.org
Showing: TODO · Priority order (highest first)
 Show (C-t)  all  [TODO]  DONE+
 Order (s)   File  [Priority]  Title
 Direction   [highest first]  lowest first
↑↓/jk row · ←/→/Space choose · Enter/Esc/b/q back · C-s save · C-g help
```

- `Up` / `Down` (or `j` / `k`, `Tab` / `Shift-Tab`) move between axes; `Left` /
  `Right` or `Space` cycle the focused axis immediately without dirtying the
  file buffer.
- `File` order cannot be inverted so children never precede their parents; its
  `Direction` row displays `n/a`. `Priority` offers `highest first` / `lowest
  first`, and `Title` offers `A-Z` / `Z-A`.
- `Enter`, `Esc`, `b`, or `q` returns to the rebuilt task list. `C-s` keeps its
  normal meaning of saving the Org file to disk.

## BUFFERING, AUTO-SAVE, AND RECOVERY

`orti` buffers edits through `taskui.OrgBuffer` (over the format-neutral
`textbuffer.TextFileBuffer`), whereas one-shot CLI subcommands (`ort done`,
`ort add`) write immediately:

- **In-memory transactions and `#<file>#` auto-save:** Every buffered action
  updates the in-memory file text and mirrors it to an Emacs-style `#<file>#`
  sibling in the same directory (for example `#tasks.org#`). While the buffer
  differs from disk, headers show `FILE MODIFIED: N edits`. Undoing back to the
  disk baseline removes `#<file>#` and shows `FILE CLEAN · Redo available`.
- **Exact-preimage save check:** Before writing, every save re-reads the target
  Org file and requires an exact byte match with the buffer's loaded baseline.
  If another process modified the file, `orti` refuses the overwrite while
  preserving the disk file, dirty buffer, undo stack, and `#<file>#` auto-save.
- **Atomic surgical writes:** Accepted saves write a temporary sibling and
  atomically replace the target file, removing `#<file>#` and resetting
  undo/redo history. When activity logging is enabled, task events are emitted
  only on save; discarded edits never log.
- **Dirty exit:** Leaving a dirty root Task List with `Esc`, `b`, `q`, or
  `Left` opens a bounded `Save` (default) / `Discard` / `Continue Editing`
  view (`C-x` uses the footer prompt described under [GLOBAL KEYS](#global-keys)).
- **Crash recovery on startup:** If a distinct `#<file>#` auto-save file is
  present when opening a task file, `orti` starts on a recovery screen offering
  `Keep for Later` (default; `Esc`, `b`, and `q` also keep `#<file>#` untouched
  and open the saved file), `Recover` (load `#<file>#` as a dirty buffer ready
  to inspect or save), and `Discard` (delete `#<file>#`).
- **External editor handoff (`e`):** Flushes any pending buffered transactions
  to the real file before suspending the TUI to `$VISUAL` or `$EDITOR`, then
  re-reads the file afterward so buffer and editor never diverge.

## NUMBERED FALLBACK

When `prompt_toolkit` is not installed or standard input/output is not a TTY,
`orti` runs its line-oriented numbered interface (using Rich tables when
available, plain text otherwise):

- **Task list:** prints the complete filtered task hierarchy (since there is no
  persistent cursor or per-row fold state) and accepts a row number to focus a
  task, `C-t` to cycle visibility, `e` to open the file in the editor, and `b`
  or `q` to leave. (`v` is highlight-bar only.)
- **Focused task menu:** prints task context and dependency status, lists
  direct subtasks by number, and offers numbered dependency navigation plus `c`
  (print the full task, comments, and local notes unfolded), `d` (mark `DONE`,
  with blocker checks), `p` (priority prompt), `e` (open heading in editor),
  `m` (open `:PROPERTIES:` drawer in editor), and `Esc` / `b` / `q` (back).
- **Prompts:** startup `#<file>#` recovery and dirty-exit confirmation use
  line-oriented `y` / `n` prompts (`Esc` cancels dirty exit).

## ENVIRONMENT

**ORTASK_FILE**
:   Task file path used when `--file` is not given.

**VISUAL**, **EDITOR**
:   External editor command used by `e` (`VISUAL` takes precedence over
    `EDITOR`; parsed with `shlex.split()`, passing `+LINE` to editors that
    support line targeting).

**ORTASK_ESC_TIMEOUT**
:   Seconds `prompt_toolkit` waits after `\x1b` to distinguish standalone `Esc`
    from an arrow or Meta sequence. Defaults to `0.05` (50ms) so `Esc` responds
    immediately; raise it on high-latency links that split escape sequences.

**ORTASK_LOG**, **ORTASK_LOG_DIR**
:   Override activity-log enablement (`on` / `off`) and directory; see
    [logging](logging.md).

## FILES

`tasks.org`
:   Default dedicated task file (see [ortask(1)](ortask.md#global-options) for
    the full discovery order).

`#<file>#`
:   Crash-recovery auto-save sibling created while buffered edits are unsaved
    and removed on save or discard.

`$XDG_CONFIG_HOME/ortask/ortask.ini` (`~/.config/ortask/ortask.ini`)
:   Optional user configuration. `[user] name` sets the default `REPORTER` and
    comment `AUTHOR` (falling back to `git config user.name`, then login name);
    `[log] enabled` enables event logging; see [config](config.md).

## FUTURE WORK

Planned changes to `orti`, in the order they are likely to land. Task IDs are
in [tasks.org](../tasks.org); [roadmap](roadmap.md) covers the whole suite.

1. **Adaptive and full-screen viewport** (`t0018`). Short views shrink to
   their content, tall ones may use the whole terminal, and a full-screen mode
   is available. The 20-row inline region above becomes the default rather
   than the only size.
2. **Terminal safety** (`t0009.6.2`). Restore the terminal after signals,
   exceptions, and terminal failures, leaving the buffer recoverable from
   `#<file>#`.
3. **Workspace completeness** (`t0016.4`, `t0016.5`, `t0016.6`). A
   hierarchical subtask list, tag editing, and terminal and performance
   coverage for the workspace.
4. **Triage at scale** (`t0039`, `t0013`). Finish shared sort and filter
   across `orti` and `ptui`, and measure responsiveness on large task files.
5. **GitHub round trip from `orti`** (`t0064`, `t0065`). Once `ort push --new`
   and comment posting exist, expose them where comments are read, so a reply
   typed in `orti` can reach the issue.

## SEE ALSO

[ortask(1)](ortask.md), [ptui](ptui.md), [projmgr.py](projmgr.md),
[dependencies](dependencies.md), [properties](properties.md),
[GitHub Issues sync](github-issues.md), [identifiers](identifiers.md)
