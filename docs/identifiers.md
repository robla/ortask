# ORTASK IDENTIFIERS — proposed specification

## STATUS

This specifies t0008's behavior. **Implemented 2026-11-09 (Claude)**, following
the working defaults below where questions are still open. Departures from the
text are listed under IMPLEMENTATION NOTES at the end of IMPLEMENTATION AND
ACCEPTANCE. Decisions attributed to RobLa come from the identifier
discussion of November 2026, including the 2026-11-08 instructions on
hyphenated prefixes, the 2026-11-09 instructions on the `tc-` form and on
`:ID:` values, and the answered questions in OPEN QUESTIONS
at the end of this document. Other rules below are **working defaults** (attributed to Codex,
Claude, or Gemini) selected to make implementation possible, not recorded
approvals. They do not block implementation unless RobLa changes them. Where a review
recommendation below narrows an earlier working default, the review
recommendation takes precedence; the earlier attribution is retained.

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
| `tb-` | `tb-YYYYMMDD-hms[-RRRRR]`: a [b1060time](https://github.com/robla/base10x60timestamp) timestamp, with a five-character random base60 suffix only if needed (**Decisions, RobLa, 2026-11-08 and 2026-11-09**, open question 11). `tb-20261109-6K2` represents 2026-11-09 06:20:02 UTC. |
| `tc-` | `tc-RRRRR-OLD`: five random base60 characters, then the clashing identifier without its leading `t`. `t0060` becomes, for example, `tc-3Kx9a-0060`. Assigned only by explicit conflict resolution. **Decision (RobLa, 2026-11-09)**, replacing the 2026-11-08 timestamp form; see Conflict identifiers. |
| `th-` | `th-` followed by 1–64 lowercase hexadecimal characters: a hash or abbreviated hash. **Decision (RobLa, 2026-11-08):** accept these forms in t0008, but do not generate them yet. An identifier is stored once; editing task contents never recomputes it. No Git repository is required. |
| `to-` | Reserved proposal (Codex) for an identifier derived from an existing Org `:ID:`. Encoding is deferred; t0008 neither generates nor recognizes this prefix as an identifier. Existing Org IDs work without it. |
| `tw` | Existing weekly identifiers, including `tw26W45` and `tw2026w45`, with optional dotted children. Retain existing equivalence of two-/four-digit years and `W`/`w`. |

The hyphen also keeps ordinary words out of the identifier grammar: without it,
`th` plus hex would match the word "the". For transient CLI addressing by source
line, commands also accept `lLINE` (see ADDRESSING AND DISPLAY); `lLINE` is a
CLI selector only and is never parsed as a heading identifier in an Org file.

### Timestamp identifiers (`tb-`)

The timestamp part follows b1060time exactly: `YYYYMMDD`, then `-`, then one
base60 character each for hour, minute, and second. The base60 alphabet is
`0-9` (0–9), `A-Z` (10–35), `a-x` (36–59). The `-` separates date and time; the local b1060time implementation uses
`time.gmtime`, so both date and time are UTC. This spec accepts no other
separator or timezone offset. An edit at 22:20:02 PST on 2026-11-08 produces
`tb-20261109-6K2`. ortask accepts only `-` there.

The optional suffix is `-` followed by five random base60 characters, drawn
the same way as the random part of a `tc-` identifier (see Conflict
identifiers): `tb-20261109-6K2-3Kx9a`. **Decision (RobLa, 2026-11-09,
answering open question 11)**, replacing the microsecond suffix of the
2026-11-08 decision.

Generation (**Decision, RobLa, 2026-11-08**, as amended 2026-11-09): use the
plain second-resolution form. If that identifier already occurs in the
document, or earlier in the same operation, add a random suffix, drawing again
until the result is unused. This keeps a batch of assignments within one second
distinct without inventing future timestamps, and needs no further clock
readings.

Timestamp generation checks local uniqueness only; no form guarantees uniqueness across
independently edited copies.

### Conflict identifiers (`tc-`)

**Decision (RobLa, 2026-11-09):** a `tc-` identifier is `tc-`, a random
base60 number, `-`, and the clashing identifier with its leading `t` removed.
Five base60 digits are enough. RobLa chose random numbers over b1060time
timestamps, wanting an identifier that is short-ish but almost certain to be
unique. RobLa accepts that disambiguating a `tb-` identifier gives a long result,
such as `tc-3Kx9a-b-20261109-6K2`, expecting that case to be rare.

| Clashing identifier | Example `tc-` identifier |
|---|---|
| `t0060` | `tc-3Kx9a-0060` |
| `t0060.1` | `tc-3Kx9a-0060.1` |
| `tw26W45` | `tc-3Kx9a-w26W45` |
| `tb-20261109-6K2` | `tc-3Kx9a-b-20261109-6K2` |

Working defaults (Claude):

- **Fixed width.** The random part is always five characters from the base60
  alphabet above, zero-padded, drawn uniformly from 0 to 60⁵ − 1
  (777,599,999) with a cryptographic source (Python's
  `secrets.randbelow(60**5)`). Because the alphabet has no `-`, the five
  characters and the following `-` always parse unambiguously.
- **Recognition.** `tc-RRRRR-OLD` is an identifier only when `t` + `OLD` is
  itself a recognized identifier. A `tc-` identifier that clashes again
  therefore nests (`tc-Ab12w-c-3Kx9a-0060`); that is expected to be rarer
  still. `OLD` keeps the clashing token verbatim, and `tc-` identifiers are
  compared exactly, with no weekly normalization inside them.
- **Uniqueness.** Only `tc-` identifiers made from the same old identifier can
  collide, and few tasks ever share one. Two such draws collide about once in
  777.6 million. Generation still checks the document and the operation's
  other candidates, drawing again on a collision. Retries need no clock, so
  they cannot stall.
- **Children.** When a parent clashes, its affected children take the new
  parent identifier plus their `.N`, so `t0060.1` under the renamed parent
  becomes `tc-3Kx9a-0060.1`. That reads the same as the child of
  `tc-3Kx9a-0060` and as the old `0060.1` with `t` removed.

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
**Decision (RobLa, 2026-11-09):** treat `:ID:` as distinct from the heading
identifier, but use the same value for both when that is not obnoxious. One
difference in scope matters here: a heading identifier only has to be unique
within its document, while Org's `org-id` expects an `:ID:` to be unique
across every file Emacs knows. Working default (Claude), until open question 12
is answered: a `tNNNN` or `tw` identifier keeps the project-prefixed form
below (`ortask-t0060`), since a bare `t0060` would collide across projects;
a `tc-` identifier may be used as the `:ID:` unchanged. Preserve existing Org
IDs verbatim. When a persistent Org ID is needed, retain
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
reload, revalidate selection bindings and retain dirty drafts for recovery
rather than silently discarding user edits (Codex review clarification). A line number alone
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
`ort done`, `ort open`, `ort archive`, `ort add --parent`) also accept `lLINE`,
where `l` is a line-number selector prefix and `LINE` is the 1-based line
number of the task heading (matching `less` and `vi`). **Clarification (RobLa, review instruction):** there is no four-digit limit
and no required zero padding. Working defaults (Gemini, retained by Codex): accept `l` followed by one or more digits with optional leading zeros
(e.g. `l42`, `l0042`, or `l123456`, where the integer is `>= 1`), never bare digits without
`l` (which remain shorthand for `tNNNN`). `lLINE` is a transient CLI selector
only and is never written into a heading or parsed as an in-file identifier, so
a task title starting with `l10n` or `l3` stays part of the title. If the
referenced 1-based line is out of range or is not a parsed task heading, the
command fails as task-not-found (exit `1`). `lLINE` resolves a specific task
line even when that task is unnumbered or shares a clashing heading ID. Read-only
`ort show lLINE` does not modify the file; mutating CLI edits (`done`, `open`,
`add --parent`) on an unnumbered task addressed via `lLINE` assign a `tb-`
identifier as part of the edit. Working default (Codex): resolve selectors once
against the original input revision before any batch mutation. Reject `l0`,
negative values, signs, and dotted line selectors. A stale source revision
requires revalidation rather than reuse of a line number.

JSON uses `"id": null` for a heading without an identifier. Existing string
IDs retain their meaning. Source line numbers, where exposed, are 1-based;
missing identifiers do not make a readable task an error. JSON field enrichment
and the `--json` shorthand remain t0058 work.

Expected visible change: TODO headings that today's parser ignores because they
lack an ID become tasks. Task counts in `ort list` and `pmgr list` rise for
such files, and the `no parseable tasks found` warning disappears for them.

## ASSIGNMENT

Working default (Codex): assign a `tb-` identifier when the user first applies
a substantive ortask edit to an unnumbered task. As implemented (working
default, Claude, open question 9): a substantive edit is any change ortask
writes to that task's own heading or body, including adding a subtask under
it; a command that changes nothing assigns nothing; and `ort archive` moves an
unnumbered task without assigning one. Browsing, reports,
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

Locally visible collisions are avoided by the random suffix (see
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
each later occurrence a fresh `tc-` identifier (see Conflict identifiers).
The preview states which task
keeps the original; changing that choice requires a revised plan. Apply only
against the document revision inspected by the plan. Recheck uniqueness before
committing the bounded, atomic file update.

A clash on a parent identifier also affects its children: `t0060` and
`t0060.1` under the second `t0060` both need new identifiers. Working default
(Claude, revised 2026-11-09 to Codex's rule from open question 8): only
descendants, by Org ancestry, whose identifiers extend the replaced one follow
it, so `t0060.1` becomes `tc-3Kx9a-0060.1`. Other descendants keep their
identifiers. Clashes that remain after that are planned the same way. (The
earlier default renumbered the whole later subtree.)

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

Known code sites that assumed what this spec removes (observed, Claude and
Gemini, 2026-11-08; all changed by the 2026-11-09 implementation):

- `orglib/syntax.py`: `HEADING_RE` requires an identifier and a title after it.
- `ortasklib/core.py:199-216`: `normalize_id()` prepends `t` and zero-pads
  `parts[0].zfill(4)` whenever `WEEK_ID_RE` and `NUMERIC_ID_RE` do not match;
  it must preserve `tb-`, `tc-`, `th-`, and `lLINE` selectors without mangling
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
  (`{core.canonical_id(item.id): item}`) for `before` and `after`, which
  collapses absent or clashing IDs, and drops the first-edit activity event
  when an unnumbered task receives its `tb-` ID on save (Gemini).
- `ortasklib/manager.py:2221-2225`: `pmgr list` drops all of a project's tasks
  when it finds a duplicate ID; this spec counts clashing tasks.

Temporary-fixture tests must cover unnumbered, mixed, and duplicate-ID trees;
repeated titles; numbered children under unnumbered parents; task scope and
heading lines inside Org blocks; titles beginning with prefix-like words
(`the`, `tbd`, `to do`, `l10n`); `lLINE` CLI addressing for `show`, `done`,
`open`, `archive`, and `add --parent` (including unnumbered and clashing tasks,
plus non-task-line errors); counts, filters, sorting, JSON, and optional-package
UI fallbacks; independent selection/editing of clashing tasks; first-edit event
logging when `tb-` is assigned; canceled edits and stale drafts; several
assignments within one second, which must produce distinct identifiers; base60
encoding of the timestamp and random suffix; `tc-` generation, its
fixed width, collision redraw, and recognition of nested and `tb-`-derived
suffixes; guarded repair, subtree
renumbering, and unresolved references; and exact preservation of unrelated
source. Existing numeric and weekly-ID behavior must continue to pass.

Deliver t0008 with parsing, browsing, `lLINE` CLI addressing, source-addressed
edits, `tb-` assignment, and the `tc-` repair path together. Update
command/format documentation when the implementation ships. `ort repair
--assign-ids` (`t0004`), `to-` generation, automatic `th-` generation, custom
task states, and cross-file identity reconciliation are deferred. t0008 remains
open until implementation and verification are complete.

### Implementation notes (Claude, 2026-11-09)

Where the implementation is narrower than, or differs from, the text above:

- **Session identity.** Each parsed task carries a `ref`: its identifier when
  that is unique in the document, otherwise its `lLINE` selector. `orti`
  carries refs forward across buffer changes by following a unique identifier
  or aligning the old and new text (`core.remap_ref`). A ref that cannot be
  followed with confidence becomes unresolvable, so an edit reports "no longer
  exists" rather than touching another heading. This is an alignment, not
  identities passed through transaction metadata (open question 10).
- **Logging.** `orti` save events pair tasks by unique identifier, then by the
  same text alignment, so a first edit is logged with its new `tb-`
  identifier and an `id` field change. Unpaired tasks are left out.
- **Timestamp validation.** The grammar checks month 01–12, day 01–31, and hour
  0–23 (`0-9A-N`), not the full calendar: `tb-20261131-…` is accepted.
  Generation draws at most 100 random suffixes before failing with an error;
  it never reads the clock again (open question 7).
- **Nesting.** `tc-` identifiers nest up to four levels in the grammar.
- **Repair preview.** A `--dry-run` and a later run draw different random
  digits. The interactive prompt applies exactly the plan it showed.
- **Block headings.** Both the task parser and the outline reader treat a
  column-0 heading as a heading inside a block, and the heading ends the block
  (open question 6). Drawer-like lines inside a block are still ignored.
- **Not done.** No structured references to heading identifiers exist yet, so
  repair has none to update. `ort repair --assign-ids` remains `t0004`.

## OPEN QUESTIONS

Questions 1–5 are answered, and the answers are already folded into the
sections above (question 1 is partly superseded); they stay here as the
record of who decided what. Questions 6–12 are open. Codex raised 6–10 in
review, and Claude rewrote them in plain language on 2026-11-09, keeping
Codex's recommendations word for word. Claude added 11 and 12.
None of them blocks starting the parser work, and the body's working default
applies until RobLa answers.

To add a recommendation, put a `- **Recommendation (Model):**` line above the
`Answer (RobLa)` line. Blank answer lines do not mean approval.

### 1. Microsecond suffix for `tb-` too (answered)

RobLa's 2026-11-08 instruction covers `tc-`. The body applies the same
"suffix only if needed" rule to `tb-`, so that several assignments in one
second stay distinct. Is that right? *(Affects the `tb-` grammar.)*

- **Recommendation (Claude):** Yes. One grammar for both prefixes is simpler
  to parse and test, and it removes the only case where ortask would knowingly
  create a duplicate.
- **Answer (RobLa):** Yes
- **Note (Claude, 2026-11-09):** superseded for `tc-` by RobLa's 2026-11-09
  random-number form. Still applies to `tb-` until question 11 is answered.
- **Recommendation (Codex, review):** Yes; use one timestamp grammar for both. Bound retries so a frozen or coarse clock cannot hang an edit (see review notes below).

### 2. How to request bulk identifier assignment (answered)

The body says plain `ort repair` never numbers headings. Is bulk assignment
wanted in t0008 at all, and if so, how is it requested? *(Affects the
`repair` CLI only.)*

- **Recommendation (Claude):** `ort repair --assign-ids`, with the usual
  preview, `--dry-run`, and `--force`. It can also wait: assignment on first
  edit covers everyday use.
- **Answer (RobLa):** "ort repair --assign-ids" would be a good task to have if we don't already have it filed.  However, I want that to assign identifiers based on the last tDDDD number in the file, and use monotonically-increasing integers.  "tc-" would only be used in commands that do conflict resolution.
- **Recommendation (Codex, review):** Agree with the recorded decision: defer `--assign-ids` to t0004 and keep numeric bulk assignment separate from first-edit timestamps and conflict repair.

### 3. Headings inside Org blocks (answered)

Should a column-0 `* ` line inside `#+begin_`…`#+end_` count as a heading? The
body says yes, matching Org and the current parser; the earlier draft said to
ignore it. *(Affects parsing of files with literal examples.)*

- **Recommendation (Claude):** Yes, follow Org. A file that Emacs reads
  differently from ortask breaks the "wiki way" promise.
- **Answer (RobLa):** Yes, follow Org.
- **Recommendation (Codex, review):** Follow RobLa’s recorded decision consistently in both task and outline parsing; changing only the task parser leaves source spans and dependency resolution inconsistent.

### 4. Unnumbered tasks from the command line (answered)

Without new selector syntax, `ort done`, `ort show`, and other ID-addressed
commands cannot reach a task until it has an identifier, so such tasks are
editable only in `orti`. Is that acceptable for t0008? *(Does not block
t0008; matters for t0058, whose report will list `"id": null` tasks.)*

- **Recommendation (Claude):** Acceptable for t0008. If it chafes, add
  `ort id LINE` (assign a `tb-` to the task heading at a line) later rather
  than a line-number selector on every command.
- **Answer (RobLa):** ID-addressed commands should also allow "lDDDD", where "l" is a new prefix, and "DDDD" corresponds to whatever 1-based line numbers (or whatever "less" and "vi" use).
- **Recommendation (Codex, review):** Use `l` followed by any positive decimal line number, without a width limit or required padding. Keep it a transient selector and resolve it before mutations shift lines.

### 5. Accept `th-` before anything generates it (answered)

The body keeps Codex's default of recognizing `th-` without generating it.
Is it worth recognizing now? *(Minor; affects parsing only.)*

- **Recommendation (Claude):** Optional either way now that the hyphen keeps
  words like "the" out. Recognizing it early means a hand-written `th-`
  identifier already works when generation lands.
- **Answer (RobLa):** Yes, let's accept it.
- **Recommendation (Codex, review):** Accept `th-` now without generation. Use exact token matching; do not introduce implicit hash-prefix lookup, which could silently make a reference ambiguous.

### 6. Should both heading readers treat blocks the same way? (open)

ortask has two pieces of code that find headings. The task reader
(`orglib/syntax.py`) counts a `* ` line inside a `#+begin_`…`#+end_` block as a
heading. The outline reader (`orglib/outline.py:39-61`), which properties and
dependencies use, skips everything inside blocks. In question 3 RobLa decided
that ortask follows Org, which counts those lines as headings (Org escapes a
literal one as `,*`). So the outline reader would have to change too.
Otherwise the task list and the dependency code disagree about where a task
ends. Should `outline.py` change to match?

- **Recommendation (Codex):** reconcile both parsers around the recorded
  decision and add paired fixtures, including escaped `,*` lines. Preserve the
  decision; do not silently retain contradictory outline behavior.
- **Recommendation (Claude):** Yes. Have both readers call one shared
  function for "is this line a heading?", so they cannot drift apart again.
  Test with a `* ` line inside a source block (a heading) and an escaped `,*`
  line (not a heading).
- **Answer (RobLa):**

### 7. Small rules for timestamp IDs (open)

Four separate small points:

1. **Impossible values.** Four base60 characters can spell numbers up to about
   13 million, but a second has only one million microseconds. Likewise the
   hour character could be `x` (59). Should ortask refuse to treat an
   impossible timestamp, such as hour 30 or a 13-million-microsecond suffix,
   as an identifier? It would then read as ordinary title text.
2. **A retry that never ends.** If the clock is stuck, "take a fresh clock
   reading and retry" could loop forever. Should there be a limit (Codex
   suggests 100 tries), after which the edit fails with an error and the
   unsaved text is kept?
3. **What the `-` means.** The b1060time README describes the `-` as a
   timezone marker, with `-` meaning UTC and no other value valid yet. Codex
   rewrote the body (Timestamp identifiers) to call it only a separator,
   citing the Python code's `time.gmtime`. Which description should the spec
   use?
4. **Sort order.** An earlier sentence said identifiers "sort
   chronologically". That is only true among identifiers from the same second.
   Should the wording be narrowed?

- **Recommendation (Codex):** validate calendar dates, hours 0–23, minutes and
  seconds 0–59, and decoded microseconds 0–999999. Keep Claude's four-character
  suffix default; its padding applies to microseconds, never line selectors.
  Describe `-` as the separator and UTC as the timestamp convention. Try at
  most 100 clock readings; if no unique candidate results, refuse assignment
  and its associated transaction with a clear retry message, preserving the
  draft. Do not generate a future timestamp or silently choose `tc-`.
- **Recommendation (Claude):** Yes to 1, 2, and 4. On 2, one retry is
  almost always enough, so the limit is only a safety net. On 3, use the
  README's wording: it is the format's own spec, written by its author. The
  body should go back to "`-` is the timezone marker; ortask accepts only `-`,
  meaning UTC". Either wording gives the same parser.
- **Answer (RobLa):**

### 8. When a clashing task has subtasks, which subtask IDs change? (open)

Example: conflict repair keeps the first `t0060` and gives the second one a new
`tc-` identifier.

```org
** TODO t0060 Write docs                ← keeps t0060
*** TODO t0060.1 Outline
** TODO t0060 Fix bug                   ← becomes tc-3Kx9a-0060
*** TODO t0060.1 Reproduce              ← must change, to tc-3Kx9a-0060.1
*** TODO tb-20261108-N3f Ask upstream   ← its own ID; nothing clashes
```

Claude's earlier working default (CONFLICT RESOLUTION) says to renumber the
whole later subtree, which would needlessly change `tb-20261108-N3f` too.
Codex suggests changing only the subtasks whose IDs start with the old parent
ID. Which rule?

- **Recommendation (Codex):** plan all changes together. Replace the clashing
  parent's identifier and rewrite only descendants whose identifiers extend
  that parent's old identifier, as determined by actual outline ancestry.
  Preserve independent descendant identifiers. Check the final candidate set
  under canonical comparison; give any remaining clashing occurrence a fresh
  `tc-` identifier. Show every affected heading in the preview. Do not treat
  source-order retention as proof of which historic task owned the identifier.
- **Recommendation (Claude):** Codex's rule. My earlier wording was broader
  than it needed to be. Once answered, the paragraph in CONFLICT RESOLUTION
  should be narrowed to match.
- **Answer (RobLa):**

### 9. Does archiving an unnumbered task give it an ID? What counts as an edit? (open)

`ort archive` moves DONE tasks into `tasks.org_archive`. If a moved task has no
identifier, should ortask give it one on the way out? Codex says yes.

Related: the body says the first "substantive edit" assigns a `tb-`
identifier, but never defines the term. For example, `ort done` on a task that
is already DONE changes nothing. Should it still assign an identifier? Codex
says no.

- **Recommendation (Codex):** assign `tb-` to an unnumbered task moved by
  archive as part of the guarded source/destination operation, checking the
  destination for generated-ID collisions too. Preserve existing identifiers
  on archive. A state command that leaves state unchanged assigns nothing.
  Adding a child to an unnumbered parent assigns the parent as already stated.
- **Recommendation (Claude):** Do not assign on archive. Archiving moves a
  finished task; it does not edit it. Org's own archiving moves the subtree as
  it is, and assigning would add collision checks against a second file. An
  archived unnumbered task can still be reached as `lLINE` in the archive
  file. Agree that a no-op assigns nothing. Define a substantive edit as any
  change ortask writes to that task's own heading or body.
- **Answer (RobLa):**

### 10. Activity log and unsaved work when IDs are missing or duplicated (open)

The activity log works out what changed in an `orti` save by comparing the
file before and after, matching tasks by ID (`ortasklib/log.py:266-278`). Tasks
without an ID, or sharing one, get mixed up or skipped. A task's first edit
gives it a new `tb-` identifier, so it looks like a brand-new task, and that
edit never reaches the log.

Two questions:

1. Should the log follow ortask's internal per-task identity (the session key
   in ADDRESSING AND DISPLAY) instead of matching by ID?
2. When the file changes outside ortask, should unsaved drafts be kept rather
   than discarded? (The body already says to keep them; this confirms it.)

- **Recommendation (Codex):** carry session identities through transaction
  metadata to logging; never infer correspondence from duplicate titles or
  line numbers after edits. If correspondence is unavailable, record a file
  operation without inventing task-level changes. Invalidate stale selection
  bindings, but retain dirty drafts for recovery and explicit reconciliation.
- **Recommendation (Claude):** Yes to both. `orti` already knows which task
  each edit targets, so record that when the edit happens instead of
  reconstructing it from a before/after diff. When it truly cannot tell, log
  "file changed" without task detail. Never throw away a person's typing.
- **Answer (RobLa):**

### 11. Keep the microsecond suffix for `tb-`? (answered)

Under question 1, two `tb-` identifiers made in the same second are told
apart by a microsecond suffix (`tb-20261109-6K2-0YHa`). On 2026-11-09 RobLa
moved `tc-` to random numbers and expressed doubts about the microsecond
approach. Should `tb-` switch to a random suffix too?

- **Recommendation (Claude):** Yes: `tb-20261109-6K2-RRRRR`, five random
  base60 characters, added only when the plain form is already taken. Both
  prefixes then share one disambiguation rule. It also removes question 7's
  clock-retry problem and the microsecond range check, since a redraw needs no
  clock. The cost is that same-second identifiers no longer sort in creation
  order, which nothing relies on.
- **Answer (RobLa, 2026-11-09):** Random suffix.
  (`tb-20261109-6K2-3Kx9a` for the second task in the same second.)

### 12. When is the same value for `:ID:` and the heading identifier obnoxious? (open)

RobLa wants the same value in both places when that is not obnoxious. Org
treats `:ID:` as unique across all of a person's Org files, but a heading
identifier only within one file. So the bare value is safe for some forms and
not others. Which forms may use the heading identifier unchanged as `:ID:`?

- **Recommendation (Claude):**
  - `tc-`: the same value. Its random part makes it unique enough everywhere.
  - `tNNNN` and `tw`: keep the project prefix (`ortask-t0060`). Every project
    has a `t0001`.
  - `tb-`: the same value. Two machines in the same second is the only
    collision risk; a suffix from question 11 makes it remote.
  - `th-`: the same value, once something generates it.
- **Answer (RobLa):**

### Note (Codex): numbers past `t9999`

Numeric-ID overflow beyond `t9999` remains outside t0008 and must fail clearly
rather than wrap or reuse an identifier. Existing explicit heading and Org
identifiers remain distinct; `lLINE` selectors never become either kind of
persistent identifier.
