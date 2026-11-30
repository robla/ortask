# Org Format Conventions for ortask.py

This is a minimal stub for the Org format that `ortask.py` should expect and
encourage. The goal is the "wiki way": plain text that is natural for humans
to read, with only enough convention for tools to help.

## Core Convention

Prefer a dedicated task file named `tasks.org`. `task.org` remains recognized
for compatibility. For project-specific names, use `NAME.task.org`, such as
`castabout.task.org` or `newsletter.task.org`.
Run `ortask.py init` to create a local `tasks.org` containing only `* Tasks`, or
use `ortask.py --file NAME.task.org init` for a project-specific filename.
For new files, put actionable work under a top-level `* Tasks` heading:

```org
* Tasks
** TODO tw26W24 Week of June 8's tasks for ElectoramaWeekly
*** TODO tw26W24.0 Promote June 10 ElectoramaWeekly episode
**** TODO tw26W24.0.1 Identify the latest episode title and URL
**** TODO tw26W24.0.2 Draft short promo copy
**** TODO tw26W24.0.3 Post to reddit (/r/electorama)
https://www.reddit.com/r/electorama/submit
**** TODO tw26W24.0.4 Post to X/Twitter
https://x.com/electorama
**** TODO tw26W24.0.5 Post to Facebook
https://facebook.com/electorama
**** TODO tw26W24.0.6 Record posted links or notes
*** TODO tw26W24.1 Prepare for June 17 ElectoramaWeekly episode

* Template
** TODO twYYWNN Week of Month Day's tasks for ElectoramaWeekly
*** TODO twYYWNN.0 Promote Month Day ElectoramaWeekly episode
**** TODO twYYWNN.0.3 Post to reddit (/r/electorama)
https://reddit.com/r/electorama
https://www.reddit.com/r/electorama/submit
**** TODO twYYWNN.0.4 Post to X/Twitter
https://x.com/electorama
**** TODO twYYWNN.0.5 Post to Facebook
https://facebook.com/electorama
```

This keeps weekly recurring chores and one-time work in the same file without
requiring custom Org extensions. Each week, copy or reopen the checklist,
adjust the title/body for the latest episode, then mark steps `DONE` as they
are completed.

`* Tasks` is preferred but not required. If it exists, ortask treats that
subtree as the task scope and ignores task-like headings elsewhere. If it does
not exist, ortask reads valid TODO/DONE task headings across the file, which is
friendlier to existing Org notes and Emacs-authored task lists.

## Task Headings

For now, ortask-compatible tasks should use:

```org
** TODO t0001 Task title
** TODO tw26W24 Weekly task title
** TODO [#A] t0002 Priority task
** DONE t0003 Completed task
```

IDs are stable references. Use lowercase `t` plus four digits for ordinary
top-level tasks, or `tw` plus an ISO-like week for weekly parent tasks.
Accepted weekly forms are `tw26W24`, `tw26w24`, `tw2026W24`, and
`tw2026w24`; the `w` in `tw` is reserved for week-based IDs. Command input may
also omit the `tw` prefix, so `ortask.py show 26W24` finds `tw26W24`. Two- and
four-digit year forms compare as the same week for lookup, so `2026w24` also
finds `tw26W24`. Use dotted children such as `t0001.1` or `tw26W24.1` for
subtasks. Body text under a task is free-form Org text and should remain
readable even if `ortask.py` is never used.

A file whose tasks use only `TODO` and `DONE` needs no keyword declaration.
`MOOT` is an optional terminal state for work that is no longer worth doing.
A file that uses it must declare it, conventionally as its top line:

```org
#+TODO: TODO | DONE MOOT
```

New task files start with that line. `ortask.py repair` reports a `MOOT`
heading in a file that doesn't declare it, and offers to add the line. The
older `SUPERSEDED` spelling is deprecated: still read as terminal, never
written, and declared only in files that already use it. A file-level
declaration can replace Emacs' global keyword list for that file, so
[`repair`](ortask.md#repair) previews changes and leaves ambiguous declarations
or potentially displaced keywords for manual editing.

Put task-specific URLs as plain body lines under the task they support, not as
extra `*` headings. That keeps the links visible in `ortask.py show` and in
interactive task details.

## Dependency properties

`ort show` reads local property drawers immediately after a heading, or after
its planning line. Drawers and ancestor relationships have source spans;
property values are not inherited. Example:

```org
#+TODO: TODO | DONE MOOT
* Tasks
** TODO t0001 Prepare data
:PROPERTIES:
:ID: example-t0001
:END:
** TODO t0002 Publish report
:PROPERTIES:
:BLOCKER: ids(example-t0001)
:END:
```

`t0002` is blocked until the heading with Org ID `example-t0001` has a declared
terminal state. Org IDs resolve across this file only, and need not resemble
the heading's stable task ID. The only supported form is Org Edna's
`ids(example-t0001 other-id)`, optionally followed by `!done?`; ortask treats
both as "blocked until every target is done". Every token inside `ids(...)` is
a literal ID. Other Edna finders and conditions, and org-depend's plain ID lists,
are unsupported expressions.

Missing/duplicate IDs, cycles, malformed or repeated dependency properties,
unsupported expressions, and targets with no recognized declared task state
are `unevaluated`. Nothing is evaluated as Lisp or resolved from another file.
Custom keyword declarations and shortcut/logging annotations are read for
dependency completion; this does not extend the other commands' task syntax.
An unresolved `#+SETUPFILE` or conflicting keyword declarations also prevent
evaluating prerequisite completion. Without a declaration, only `DONE` is
terminal; undeclared `MOOT` or `SUPERSEDED` prerequisites are unevaluated.

Parent/child relationships and a parent's local `ORDERED` property supply
informational open-subtask and unfinished-predecessor details. The pure
resolver also supports an explicit `structural=True` argument and local
`NOBLOCKING` exemptions, but `ort show` leaves structural blocking off pending
a configuration decision. Checkbox dependencies are not implemented.
`orti` creates IDs and edits blockers (`t0056.3`). Completing a task with an
unmet blocker asks first, and completing it anyway removes that blocker, so the
file stays in a state Org with Edna would produce (`t0056.4`, see
[dependencies](dependencies.md#completion-t00564)).

## Discovery Direction

Project tooling should prefer explicit task-file names over generic Org files.
The resolution order is:

1. An explicit CLI file option, such as `--file`.
2. `ORTASK_FILE`, for `ortask.py`.
3. Walk from the current directory upward, nearest directory first, looking for:
   `tasks.org`, then `task.org`, then exactly one `*.task.org`, then
   compatibility names.
4. Compatibility names, in order: `TODO.org`, exactly one other `TODO*.org`,
   then `todo.org`.
5. As a compatibility fallback, use exactly one generic `*.org` in the original
   current directory only.

Automatic discovery excludes every file whose basename ends in
`-private.org`. An explicit `--file` or `ORTASK_FILE` may still select one;
those mechanisms express the user's choice rather than making a guess.

Ambiguity should stop resolution rather than silently choosing alphabetically.
For example, two `*.task.org` files in the same directory require `--file` or a
rename to `tasks.org`. A named file such as `castabout.task.org` is still an
ortask-compatible task file and is preferred over generic files such as
`castabout.org`. This follows the useful part of `castabout.py`'s resolver:
canonical task filenames are automatic, but generic Org files are never guessed
when several plausible files exist.

This convention should be acceptable for Emacs/Org users because it does not
invent a custom file format; it only reserves a clearer filename. Upward search
also matches the common project-root pattern used by editor tooling.
