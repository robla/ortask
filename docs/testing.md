# Testing Plan

This document defines nine high-value tests for refactoring the ortask suite
into shared library modules. The goal is not exhaustive coverage; it is a small
suite that catches regressions in the behaviors the scripts currently share.

Use `pytest` and small temporary Org files. Tests should avoid real user files
and should not depend on `~/.config/ortask` unless `XDG_CONFIG_HOME` is pointed
at a temporary directory.

When `pytest-xdist` is installed, `tests/conftest.py` runs the suite in
parallel; otherwise it runs serially. Use `pytest -n 0` to force a serial run.

`.githooks/pre-commit` runs `pytest -q` and blocks the commit if it fails.
Enable it once per clone with `git config core.hooksPath .githooks`.

## Dependency inspection (t0056.1)

`python3 -m pytest -q tests/test_dependencies.py` checks generic outline spans
(including CRLF and Unicode), block exclusion, ancestor context, malformed
drawers, Edna `ids(...)` blockers (and the forms rejected as unsupported),
`ORDERED` under grouping headings, file-wide Org IDs, reverse
dependents, duplicate/missing IDs, cycles, and conservative keyword handling.
Structural relationships are informational by default; resolver opt-in and
`NOBLOCKING` are covered separately. CLI fixtures check shorthand lookup,
dependency output, and unchanged file bytes. All fixtures are temporary.

The task UI's `t0056.2` is covered in `tests/test_ortask_suite.py`.
The tests cover:

- task-list markers for blocked, unevaluated, ready, unrelated, and finished
  tasks;
- a buffered state change clearing a marker, and undo restoring it;
- the dim note in rendered rows;
- `task_metadata()` for healthy, planning-only, absent, malformed, misplaced,
  repeated, and CRLF drawers; `change_body()` preserving that prefix and refusing
  text that would become metadata; `[ Properties (N) ]` and workspace `e`
  reaching the editor at the heading, drawer, or problem line, including through
  a real session, the dirty-field choice, and the numbered `m` action;
- the Dependencies screen's empty state, problems, and both navigation
  directions, with draft preservation and status refresh on Back;
- the numbered fallback's markers, `ort show` block, and navigation.

The inspection cases assert that the file on disk is unchanged. Blocker-edit
tests cover candidate filtering, cycles, existing and generated Org IDs,
bounded drawer changes, and deletion of the last target. A keyboard session
exercises the picker in both directions, cancellation, remove, undo/redo,
recovery text, and save without changing CRLF line endings.

## Completion checks (t0056.4)

`tests/test_dependencies.py` covers `completion_check` for DONE and MOOT
targets, moves it does not judge, abandoned/undeclared/missing/malformed
blockers, the open-subtask note, and blocker removal. CLI cases cover refusal
without a terminal, `--remove-blockers` with its log detail, malformed
blockers, the prompt's cancel default, and MOOT prerequisites. orti cases
cover the choice list, one-step undo, the numbered fallback, and keyboard
sessions for the task-list toggle and workspace save.

## Properties editor (t0016.5.1)

`tests/test_properties_editor.py` covers bounded drawer patches, repeated field
occurrences, empty/missing drawers, validation, CRLF source preservation in the
pure adapter, immediate `OrgBuffer` staging without `APPLY`/`CANCEL` rows,
in-place `C-/`/`C-r` undo/redo, global-exit protection for unfinished text
prompts, stale drawer refusal, occurrence rebasing across edits, Body draft
preservation, and real keyboard edit/Back/Ctrl-S save flows. Existing workspace
tests cover the `e` handoff at the heading or selected field and
malformed-drawer repair. Test data and saves are temporary.

## 1. Parse Standard Task Tree

Verify that `orglib.syntax.parse_org()` (re-exported as `core.parse_org`) reads the `* Tasks` subtree when present and
otherwise reads valid TODO/DONE task headings across the file. It should return
`TodoItem` records with IDs, priority cookies, tags, line numbers, and body
lines. Include prose before and after `* Tasks` to prove unrelated sections are
ignored when the explicit section exists.

## 2. Normalize and Match Weekly IDs

Verify that `normalize_id()` and `canonical_id()` treat `26W24`, `26w24`,
`tw26W24`, `tw2026W24`, and `tw2026w24` as the same task lookup key while
preserving the stored ID on parsed items.

## 3. Filter Root TODO Tasks

Given a mixed tree with TODO, DONE, top-level tasks, and subtasks, verify that
task filtering can produce the `projmgr.py list` view: only root-level parsed
tasks and only TODO tasks by default. Also verify `--all` includes root-level
DONE tasks but still excludes subtasks, including for files without `* Tasks`.

## 4. Discover Local Org File

In temporary project directories, verify task-file lookup order: explicit file
and `ORTASK_FILE` first; then an upward walk from the current directory that
prefers `tasks.org`, `task.org`, exactly one `*.task.org`, and compatibility names
(`TODO.org`, one other `TODO*.org`, `todo.org`). Confirm the nearest directory
wins, multiple same-tier matches are ambiguous, `*.task.org` beats generic
`*.org`, and generic fallback is used only when exactly one exists in the
original current directory.

## 5. Add Top-Level and Subtask

Using a temporary Org file, verify that adding a top-level task allocates the
next `tNNNN` ID and inserts under `* Tasks`. Then add a subtask under an
existing parent and verify it gets the next dotted child ID, is inserted after
the parent’s existing descendants, and preserves unrelated prose.
Also verify that `ortask.py add` creates `tasks.org` only when no task file is
discovered, and does not append `* Tasks` to arbitrary existing Org prose.
Verify separately that `ortask.py init` bypasses upward discovery, initializes
missing or empty dedicated task files, and preserves nonempty files exactly.

## 6. Toggle Task State In Place

Verify that marking a task `done` and reopening it modifies only the matched
heading line. The test should compare surrounding text, body lines, blank
lines, tags, and unrelated tasks before and after the edit.

## 7. Detect Repair Problems

Verify that validation reports duplicate IDs (compared canonically) and dotted
subtask IDs that do not match the nearest task ancestor, and that TODO/DONE
headings without IDs are *not* reported (`t0008`). `tests/test_identifiers.py`
covers the identifier grammar, `lLINE` selectors, ambiguity refusal, `tb-`
assignment on first edit, the `tc-` repair plan, and the interactive and
logging paths for unnumbered and clashing tasks.

Keyword declarations (`t0023`) are one automated fix; clashing identifiers
(`t0008`) are the other. Keyword fixtures cover:

- a clean `TODO`/`DONE` file with no declaration;
- `MOOT` in prose and inside blocks;
- undeclared `MOOT` and `SUPERSEDED`;
- extending an existing declaration while keeping its annotations;
- `SEQ_TODO`;
- the cases that refuse a fix: several declaration lines, `MOOT` declared
  active, a missing `|`, a foreign `NEXT` keyword, and `#+SETUPFILE`;
- a kept mode line and a missing final newline;
- the confirm, decline, no-TTY, `--force`, and `--dry-run` paths.

Every one runs against a temporary file.

## 8. Summarize Projects for projmgr

Build a temporary workspace with multiple project directories, hidden/skipped
directories, and selected Org files. Verify the manager layer lists only valid
projects, reports each project’s selected task file, and returns only top-level
task summaries. Include one project with task headings but no `* Tasks` section,
and one project with no parseable tasks that produces a warning rather than
crashing.

`tests/test_report.py` covers `pmgr report` (`t0058`) over a fixture registry:
registry priority order, a high-priority section weighted by project priority,
closed parents kept for open subtasks, tasks without IDs and with
clashing IDs, every problem status, an empty registry, the exact `standard`
layout, the pager only on a terminal, and that the command writes nothing.

## 9. CLI Smoke Tests

Run the scripts against temporary fixtures with subprocess:

```sh
./ortask.py --file /tmp/example.org list
./ortask.py --file /tmp/example.org show t0001
./projmgr.py --registry /tmp/workspace list --format json
./projmgr.py --registry /tmp/workspace -i
```

For `projmgr.py -i`, provide input such as `q\n` and assert it exits cleanly
after printing the project list. These smoke tests confirm the top-level scripts
still import the refactored library correctly and keep their basic command
contracts.

## Refactor Gate

Before and after each architecture step, run:

```sh
python3 -m py_compile ortask.py projmgr.py ortasklib/*.py orglib/*.py
python3 -m pytest -q
```

The first seven tests should pass before moving code out of `ortask.py`; the
manager and smoke tests should pass before removing script-to-script imports.

## Activity Log Gate

`tests/test_logging.py` uses temporary registries and log directories to cover
opt-in configuration, config preservation, UTF-8 truncation, concurrent
appenders, every documented `WHEN` form, multi-month filtering, raw JSON
passthrough, task/project write events, `cdproj`, and TUI save versus discard.
No test enables logging against the configured user registry.

## Interactive PTY Gate

Interactive rendering also has a POSIX PTY regression using only temporary Org
files. It drives a long task list through scrolling, live terminal resize,
Help, and controlled exit, then verifies the retained factual footer, restored
terminal attributes, absence of alternate-screen entry, and placement of the
next prompt. Pipe-input tests remain the faster layer for detailed view-stack
and persistence transitions. Run both layers with the normal suite:

```sh
python3 -m pytest -q
```
