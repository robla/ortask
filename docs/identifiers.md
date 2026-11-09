# ORTASK IDENTIFIERS — proposed specification

## STATUS

This specifies intended behavior for t0008; it is not a description of the
current release. Decisions attributed to RobLa come from the identifier
discussion of November 2026, including his 2026-11-08 instructions on `tc`
suffixes, hyphenated prefixes, and the resolved questions at the end of this
document. Other rules below are **working defaults** (attributed to Codex,
Claude, or Gemini) selected to make implementation possible, not recorded
approvals. They do not block implementation unless RobLa changes them.

## DESCRIPTION

ortask reads Org tasks with missing or conflicting identifiers. An identifier
is a reference to a task, not evidence that two records are the same task.
Distinct headings remain distinct even when their identifiers match.

**Decision (RobLa):** numeric `t` identifiers remain preferred. Unnumbered
tasks receive `tb` identifiers at appropriate times. `tc` identifiers are used
when a document contains conflicting identifiers and the user asks ortask to
resolve them. Collisions are handled rather than assumed impossible.

## IDENTIFIER FORMS

**Decision (RobLa, 2026-11-08):** every new identifier prefix (`tb`, `tc`,
`th`, `to`) is followed by a hyphen: `tb-20261109-6K2`, never
`tb20261109-6K2`. The existing `t` and `tw` forms are unchanged and take no
hyphen.

Prefixes are listed alphabetically. Prefixes are lowercase; suffixes are
case-sensitive except for existing weekly-ID normalization. Every form may be
followed by dotted numeric child components, such as `.1.2`.

| Prefix | Form and meaning |
|---|---|
| `t` | `t` + four digits (`t0001`–`t9999`), the current grammar. Existing numeric identifiers remain valid and preferred. Automatic assignment on first edit of an existing unnumbered task uses `tb-`; explicit bulk assignment via `ort repair --assign-ids` (follow-up task `t0004`) assigns monotonically-increasing `tNNNN` integers after the highest `tNNNN` in the file (**Decision, RobLa, 2026-11-08**). |
| `tb-` | `tb-YYYYMMDD-hms[-uuuu]`: a [b1060time](https://github.com/robla/base10x60timestamp) timestamp, with the microsecond suffix only if needed (**Decision, RobLa, 2026-11-08**). `tb-20261109-6K2` represents 2026-11-09 06:20:02 UTC. |
| `tc-` | `tc-YYYYMMDD-hms[-uuuu]`: same grammar as `tb-`, assigned only by explicit conflict resolution. **Decision (RobLa, 2026-11-08):** a b1060time timestamp, with the microsecond suffix only if needed. |
| `th-` | `th-` followed by 1–64 lowercase hexadecimal characters: a hash or abbreviated hash. **Decision (RobLa, 2026-11-08):** accept these forms in t0008, but do not generate them yet. An identifier is stored once; editing task contents never recomputes it. No Git repository is required. |
| `to-` | Reserved proposal (Codex) for an identifier derived from an existing Org `:ID:`. Encoding is deferred; t0008 neither generates nor recognizes this prefix as an identifier. Existing Org IDs work without it. |
| `tw` | Existing weekly identifiers, including `tw26W45` and `tw2026w45`, with optional dotted children. Retain existing equivalence of two-/four-digit years and `W`/`w`. |

The hyphen also keeps ordinary words out of the identifier grammar: without it,
`th` plus hex would match the word "the". For transient CLI addressing by source
line, commands also accept `lDDDD` (see ADDRESSING AND DISPLAY); `lDDDD` is a
CLI selector only and is never parsed as a heading identifier in an Org file.

### Timestamp identifiers (`tb-`, `tc-`)

The timestamp part follows b1060time exactly: `YYYYMMDD`, then `-`, then one
base60 character each for hour, minute, and second. The base60 alphabet is
`0-9` (0–9), `A-Z` (10–35), `a-x` (36–59). In b1060time the `-` is the
timezone marker and means UTC, which is its only valid value; the date is
therefore the UTC date too. An edit at 22:20 PST on 2026-11-08 produces
`tb-20261109-6K2`. ortask accepts only `-` there.

The optional suffix is `-` followed by the microseconds within that second,
0–999999, in the same base60 alphabet. Working default (Claude): always four
characters, zero-padded, so identifiers from the same second sort
chronologically in plain ASCII order. 123456 µs is `0YHa`, giving
`tc-20261109-6K2-0YHa`.

Generation (**Decision, RobLa, 2026-11-08**, confirming Claude's recommendation
for both `tb-` and `tc-`): use the plain second-resolution form. If that
identifier already occurs in the document, or earlier in the same operation, add
the microsecond suffix from the same clock reading. If that too occurs, take a
fresh clock reading and retry. This keeps a batch of assignments within one
second distinct without inventing future timestamps.

Generation checks local uniqueness only; no form guarantees uniqueness across
independently edited copies.

## ORG REPRESENTATION

A heading contains a state, optional priority, optional heading identifier,
title, and optional tags:

```org
** TODO [#A] Buy supplies :errands:
** TODO [#A] tb-20261109-6K2 Buy supplies :errands:
```

Only a complete recognized identifier token immediately after the state and
optional priority is an identifier. Other text remains part of the title.
An identifier-only heading has an empty title. Ordinary headings without a
supported task-state keyword remain outline headings, not tasks.

Retain the existing supported states and task scope: use the `* Tasks`
subtree when present, otherwise the whole file. Custom keyword support is
outside t0008.

**Decision (RobLa, 2026-11-08, confirming Claude's recommendation):** a
column-0 heading line is a heading even inside `#+begin_`…`#+end_`, as in Org
itself (which escapes such lines in blocks as `,*`) and as in ortask's current
task parser. This revises Codex's earlier "ignore heading-like text in Org
blocks", which would have been both new behavior and a departure from Org.

Heading identifiers and Org `:ID:` properties are separate references.
Preserve existing Org IDs verbatim. When a persistent Org ID is needed, retain
[the readable-ID policy](dependencies.md#org-id-format): initially use
`<project-or-directory-prefix>-<heading-identifier>` (for example
`ortask-tb-20261109-6K2`), then preserve it through heading renames and moves.
Assign a heading identifier first if needed. Do not create a property drawer
merely to list or edit an unnumbered task.

## ADDRESSING AND DISPLAY

A heading identifier is scoped to its document. Two projects may each have
`t0008`. Duplicate heading identifiers within one document are ambiguous;
duplicate Org IDs are a separate diagnostic. Comparison uses the existing
weekly normalization, otherwise exact matching. Every duplicate check uses the
same comparison.

Internally, every task has a document-local identity independent of either
identifier. Use an opaque session key mapped to its source span and buffer
revision. Retain keys across ortask-controlled patches; after an external
reload, revalidate or discard stale selections and drafts. A line number alone
is not a persistent identity. Do not collapse tasks into an ID-keyed dictionary.

Lists and project counts include unnumbered and clashing tasks. Show an
unnumbered marker or a clash marker with source line where useful; never show
`None` as a label. Structure follows Org heading ancestry rather than
identifier prefixes: a task's parent is its nearest ancestor heading that is a
task, so a TODO under a non-task heading under another TODO is that TODO's
subtask (working default, Claude; this matches today's level-based JSON tree).
Sorting has a source-order tiebreaker and accepts absent IDs.

Existing CLI commands that take an identifier require exactly one match.
An ambiguous lookup reports candidate lines and refuses the operation;
it never selects the first match. Interactive selection addresses a specific
heading through its session key.

**Decision (RobLa, 2026-11-08):** ID-addressed CLI commands (`ort show`,
`ort done`, `ort open`, `ort archive`, `ort add --parent`) also accept `lDDDD`,
where `l` is a line-number selector prefix and `DDDD` is the 1-based line
number of the task heading (matching `less` and `vi`). Working defaults
(Gemini): accept `l` followed by one or more digits with optional leading zeros
(e.g. `l42` or `l0042`, where the integer is `>= 1`), never bare digits without
`l` (which remain shorthand for `tNNNN`). `lDDDD` is a transient CLI selector
only and is never written into a heading or parsed as an in-file identifier, so
a task title starting with `l10n` or `l3` stays part of the title. If the
referenced 1-based line is out of range or is not a parsed task heading, the
command fails as task-not-found (exit `1`). `lDDDD` resolves a specific task
line even when that task is unnumbered or shares a clashing heading ID. Read-only
`ort show lDDDD` does not modify the file; mutating CLI edits (`done`, `open`,
`add --parent`) on an unnumbered task addressed via `lDDDD` assign a `tb-`
identifier as part of the edit.

JSON uses `"id": null` for a heading without an identifier. Existing string
IDs retain their meaning. Source line numbers, where exposed, are 1-based;
missing identifiers do not make a readable task an error. JSON field enrichment
and the `--json` shorthand remain t0058 work.

Expected visible change: TODO headings that today's parser ignores because they
lack an ID become tasks. Task counts in `ort list` and `pmgr list` rise for
such files, and the `no parseable tasks found` warning disappears for them.

## ASSIGNMENT

Working default (Codex): assign a `tb-` identifier when the user first applies
a substantive ortask edit to an unnumbered task. Browsing, reports,
external-editor launch, canceled edits, and unchanged saves do not assign
identifiers. Existing numbered-task creation (`ort add`) continues to use its
current `tNNNN` allocation rules.

Working default (Claude): a missing identifier is never a problem for plain
`ort repair`. It does not count toward exit status 2, and plain `ort repair`
does not number headings.

**Decision (RobLa, 2026-11-08):** explicit bulk assignment will be requested via
`ort repair --assign-ids` (tracked as follow-up task `t0004` rather than blocking
`t0008`), and must assign monotonically-increasing `tNNNN` identifiers starting
after the last `tNNNN` number in the file (and its archive), rather than `tb-`
or `tc-`. `tc-` is used only in commands that perform conflict resolution.

Generate the UTC timestamp when applying the edit and insert the identifier
in the heading. Include assignment and the requested edit in one undoable
transaction; persist only through the normal save path. Preserve surrounding
text, properties, tags, whitespace, and line endings with bounded patches.
An external editor's changes are reparsed; ortask does not silently number
other headings after that editor returns.

A new child of an unnumbered parent first gives the parent a `tb-`
identifier, then takes the parent's identifier plus `.N` under the existing
child rules (working default, Claude).

Locally visible collisions are avoided by the microsecond suffix (see
Timestamp identifiers). A collision that arrives from elsewhere — for example
two copies of the file edited independently and merged — is retained and
reported; ortask does not silently renumber it or refuse the user's edit.
Distinct internal identities keep the tasks independently editable. Explicit
conflict resolution supplies the recovery path. (This narrows Codex's earlier
default, which retained locally generated collisions too.)

## CONFLICT RESOLUTION

Reading a clash does not modify the document or prevent browsing it. Explicit
identifier repair through `ort repair` diagnoses all clashes and presents the
exact affected headings and proposed replacements before writing, using the
existing confirmation, `--dry-run`, and `--force` conventions.

Working default (Codex): retain the first occurrence in source order and give
each later occurrence a fresh `tc-` identifier. The preview states which task
keeps the original; changing that choice requires a revised plan. Apply only
against the document revision inspected by the plan. Recheck uniqueness before
committing the bounded, atomic file update.

A clash on a parent identifier also affects its children: `t0060` and
`t0060.1` under the second `t0060` both need new identifiers. Working default
(Claude): renumber the later subtree together, so its children become
`tc-….1` and so on, keeping the subtree's internal structure.

Do not rewrite Org IDs merely because heading identifiers clash. Update a
structured reference only when its target is unambiguous. Leave ambiguous
references unchanged and report them for human resolution; never perform a
blind prose replacement. Duplicate Org IDs are reported separately and are not
automatically repaired by this heading-ID operation. No cross-file rewriting,
task merging, or Git conflict-marker resolution is included in t0008.

## IMPLEMENTATION AND ACCEPTANCE

Keep syntax and source spans in `orglib`; assignment, comparison policy, and
repair planning belong in `ortasklib`. Move UI selection, drafts, dependency
lookups for selected tasks, and edit targets off assumptions of unique heading
IDs. Commands addressed by ID retain their uniqueness checks. Existing Org-ID
ambiguity continues to produce unevaluated dependency status.

Known code sites that assume what this spec removes (observed, Claude and
Gemini, 2026-11-08):

- `orglib/syntax.py`: `HEADING_RE` requires an identifier and a title after it.
- `ortasklib/core.py:199-216`: `normalize_id()` prepends `t` and zero-pads
  `parts[0].zfill(4)` whenever `WEEK_ID_RE` and `NUMERIC_ID_RE` do not match;
  it must preserve `tb-`, `tc-`, `th-`, and `lDDDD` selectors without mangling
  them (Gemini).
- Subtrees found by identifier prefix rather than ancestry:
  `ortasklib/tasks.py:150` (`show_lines`), `ortasklib/tasks.py:232-236`
  (`add_task` `--parent` insertion point, Gemini), `ortasklib/tasks.py:786`
  (`change_subtree_state`), `ortasklib/taskui.py:590`.
- `ortasklib/tasks.py:300-316`: `change_text()` re-matches `HEADING_RE` with a
  mandatory `id` group (Gemini).
- `ortasklib/tasks.py:1298-1324`: `find_repair_problems()` compares raw ID
  strings (missing `tw26W45` vs. `tw2026w45`, which `manager.summarize_projects`
  normalizes), assumes every task on `parent_stack` has a string `tid`, and
  flags unnumbered headings under `* Tasks` as repair problems (Claude, Gemini).
- `ortasklib/log.py:266-278`: `_record_task_edits()` builds ID-keyed dicts
  (`{core.canonical_id(item.id): item}`) for `before` and `after`, which raises
  on `id=None`, collapses clashing IDs, and drops the first-edit activity event
  when an unnumbered task receives its `tb-` ID on save (Gemini).
- `ortasklib/manager.py:2221-2225`: `pmgr list` drops all of a project's tasks
  when it finds a duplicate ID; this spec counts clashing tasks.

Temporary-fixture tests must cover unnumbered, mixed, and duplicate-ID trees;
repeated titles; numbered children under unnumbered parents; task scope and
heading lines inside Org blocks; titles beginning with prefix-like words
(`the`, `tbd`, `to do`, `l10n`); `lDDDD` CLI addressing for `show`, `done`,
`open`, `archive`, and `add --parent` (including unnumbered and clashing tasks,
plus non-task-line errors); counts, filters, sorting, JSON, and optional-package
UI fallbacks; independent selection/editing of clashing tasks; first-edit event
logging when `tb-` is assigned; canceled edits and stale drafts; several
assignments within one second, which must produce distinct identifiers; base60
encoding of the timestamp and microsecond suffix; guarded repair, subtree
renumbering, and unresolved references; and exact preservation of unrelated
source. Existing numeric and weekly-ID behavior must continue to pass.

Deliver t0008 with parsing, browsing, `lDDDD` CLI addressing, source-addressed
edits, `tb-` assignment, and the `tc-` repair path together. Update
command/format documentation when the implementation ships. `ort repair
--assign-ids` (`t0004`), `to-` generation, automatic `th-` generation, custom
task states, and cross-file identity reconciliation are deferred. t0008 remains
open until implementation and verification are complete.

## RESOLVED QUESTIONS (2026-11-08)

RobLa's answers below are incorporated into the specification sections above
and retained here as decision provenance.

### 1. Microsecond suffix for `tb-` too

RobLa's 2026-11-08 instruction covers `tc-`. The body applies the same
"suffix only if needed" rule to `tb-`, so that several assignments in one
second stay distinct. Is that right? *(Affects the `tb-` grammar.)*

- **Recommendation (Claude):** Yes. One grammar for both prefixes is simpler
  to parse and test, and it removes the only case where ortask would knowingly
  create a duplicate.
- **Answer (RobLa):** Yes

### 2. How to request bulk identifier assignment

The body says plain `ort repair` never numbers headings. Is bulk assignment
wanted in t0008 at all, and if so, how is it requested? *(Affects the
`repair` CLI only.)*

- **Recommendation (Claude):** `ort repair --assign-ids`, with the usual
  preview, `--dry-run`, and `--force`. It can also wait: assignment on first
  edit covers everyday use.
- **Answer (RobLa):** "ort repair --assign-ids" would be a good task to have if we don't already have it filed.  However, I want that to assign identifiers based on the last tDDDD number in the file, and use monotonically-increasing integers.  "tc-" would only be used in commands that do conflict resolution.

### 3. Headings inside Org blocks

Should a column-0 `* ` line inside `#+begin_`…`#+end_` count as a heading? The
body says yes, matching Org and the current parser; the earlier draft said to
ignore it. *(Affects parsing of files with literal examples.)*

- **Recommendation (Claude):** Yes, follow Org. A file that Emacs reads
  differently from ortask breaks the "wiki way" promise.
- **Answer (RobLa):** Yes, follow Org.

### 4. Unnumbered tasks from the command line

Without new selector syntax, `ort done`, `ort show`, and other ID-addressed
commands cannot reach a task until it has an identifier, so such tasks are
editable only in `orti`. Is that acceptable for t0008? *(Does not block
t0008; matters for t0058, whose report will list `"id": null` tasks.)*

- **Recommendation (Claude):** Acceptable for t0008. If it chafes, add
  `ort id LINE` (assign a `tb-` to the task heading at a line) later rather
  than a line-number selector on every command.
- **Answer (RobLa):** ID-addressed commands should also allow "lDDDD", where "l" is a new prefix, and "DDDD" corresponds to whatever 1-based line numbers (or whatever "less" and "vi" use).

### 5. Accept `th-` before anything generates it

The body keeps Codex's default of recognizing `th-` without generating it.
Is it worth recognizing now? *(Minor; affects parsing only.)*

- **Recommendation (Claude):** Optional either way now that the hyphen keeps
  words like "the" out. Recognizing it early means a hand-written `th-`
  identifier already works when generation lands.
- **Answer (RobLa):** Yes, let's accept it.
