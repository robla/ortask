# ORTASK IDENTIFIERS — proposed specification

## STATUS

This specifies intended behavior for t0008; it is not a description of the
current release. Decisions attributed to RobLa come from the identifier
discussion of November 2026. Other rules below are **working defaults
(Codex)** selected to make implementation possible, not recorded approvals.
They do not block implementation unless RobLa changes them.

## DESCRIPTION

ortask reads Org tasks with missing or conflicting identifiers. An identifier
is a reference to a task, not evidence that two records are the same task.
Distinct headings remain distinct even when their identifiers match.

**Decision (RobLa):** numeric `t` identifiers remain preferred. Unnumbered
tasks receive `tb` identifiers at appropriate times. `tc` identifiers are used
when a document contains conflicting identifiers and the user asks ortask to
resolve them. Collisions are handled rather than assumed impossible.

## IDENTIFIER FORMS

Prefixes are listed alphabetically. Prefixes are lowercase; suffixes are
case-sensitive except for existing weekly-ID normalization. Recognized forms
may have dotted numeric child components, such as `.1.2`.

| Prefix | Form and meaning |
|---|---|
| `t` + digits | `tNNNN`, optionally followed by dotted children. Existing numeric identifiers remain valid and preferred; automatic assignment to an existing unnumbered task uses `tb` instead. |
| `tb` | `tbYYYYMMDD-hms`, with one base60 character each for UTC hour, minute, and second. `tb20261109-6K2` represents 2026-11-09 06:20:02 UTC. See [b1060time](https://github.com/robla/base10x60timestamp). Second-resolution timestamps can collide. |
| `tc` | An identifier assigned by explicit conflict resolution. Working default (Codex): `tc` followed by 32 lowercase hexadecimal characters from a newly generated UUID4. Retry if the candidate already occurs in the document. |
| `th` | `th` followed by 1–64 hexadecimal characters: a hash or abbreviated hash. Working default (Codex): accept these forms but do not generate them in t0008. An identifier is stored once; editing task contents never recomputes it. No Git repository is required. |
| `to` | Reserved proposal (Codex) for an identifier derived from an existing Org `:ID:`. Encoding is deferred; t0008 neither generates nor recognizes this prefix as an identifier. Existing Org IDs work without it. |
| `tw` | Existing weekly identifiers, including `tw26W45` and `tw2026w45`, with optional dotted children. Retain existing equivalence of two-/four-digit years and `W`/`w`. |

The UUID suffix for `tc` and the accepted hash lengths are working defaults
(Codex), not additional decisions by RobLa. Generation checks local uniqueness;
no form guarantees uniqueness across independently edited copies.

## ORG REPRESENTATION

A heading contains a state, optional priority, optional heading identifier,
title, and optional tags:

```org
** TODO [#A] Buy supplies :errands:
** TODO [#A] tb20261109-6K2 Buy supplies :errands:
```

Only a complete recognized identifier token immediately after the state and
optional priority is an identifier. Other text remains part of the title.
An identifier-only heading has an empty title. Ordinary headings without a
supported task-state keyword remain outline headings, not tasks.

Retain the existing supported states and task scope: use the `* Tasks`
subtree when present, otherwise the whole file. Ignore heading-like text in
Org blocks. Custom keyword support is outside t0008.

Heading identifiers and Org `:ID:` properties are separate references.
Preserve existing Org IDs verbatim. When a persistent Org ID is needed, retain
[the readable-ID policy](dependencies.md#org-id-format): initially use
`<project-or-directory-prefix>-<heading-identifier>`, then preserve it through
heading renames and moves. Assign a heading identifier first if needed. Do not
create a property drawer merely to list or edit an unnumbered task.

## ADDRESSING AND DISPLAY

A heading identifier is scoped to its document. Two projects may each have
`t0008`. Duplicate heading identifiers within one document are ambiguous;
duplicate Org IDs are a separate diagnostic. Comparison uses the existing
weekly normalization, otherwise exact matching.

Internally, every task has a document-local identity independent of either
identifier. Use an opaque session key mapped to its source span and buffer
revision. Retain keys across ortask-controlled patches; after an external
reload, revalidate or discard stale selections and drafts. A line number alone
is not a persistent identity. Do not collapse tasks into an ID-keyed dictionary.

Lists and project counts include unnumbered and clashing tasks. Show an
unnumbered marker or a clash marker with source line where useful; never show
`None` as a label. Structure follows Org heading ancestry, including intervening
non-task headings, rather than identifier prefixes. Sorting has a source-order
tiebreaker and accepts absent IDs.

Existing CLI commands that take an identifier require exactly one match.
An ambiguous lookup reports candidate lines and refuses the operation;
it never selects the first match. Interactive selection addresses a specific
heading through its session key. No new persistent line-number identifier or
CLI selector syntax is required for t0008.

JSON uses `"id": null` for a heading without an identifier. Existing string
IDs retain their meaning. Source line numbers, where exposed, are 1-based;
missing identifiers do not make a readable task an error. JSON field enrichment
and the `--json` shorthand remain t0058 work.

## ASSIGNMENT

Working default (Codex): assign a `tb` identifier when the user first applies
a substantive ortask edit to an unnumbered task, or explicitly requests missing
identifier repair. Browsing, reports, external-editor launch, canceled edits,
and unchanged saves do not assign identifiers. Existing numbered-task creation
continues to use its current allocation rules.

Generate the UTC timestamp when applying the edit and insert the identifier
in the heading. Include assignment and the requested edit in one undoable
transaction; persist only through the normal save path. Preserve surrounding
text, properties, tags, whitespace, and line endings with bounded patches.
An external editor's changes are reparsed; ortask does not silently number
other headings after that editor returns.

If a generated `tb` already occurs, retain the collision and report it; do not
silently switch to `tc`, invent a future timestamp, or refuse the user's edit.
Distinct internal identities keep the tasks independently editable. Explicit
conflict resolution supplies the recovery path.

## CONFLICT RESOLUTION

Reading a clash does not modify the document or prevent browsing it. Explicit
identifier repair through `ort repair` diagnoses all clashes and presents the
exact affected headings and proposed replacements before writing, using the
existing confirmation, `--dry-run`, and `--force` conventions.

Working default (Codex): retain the first occurrence in source order and give
each later occurrence a fresh `tc` identifier. The preview states which task
keeps the original; changing that choice requires a revised plan. Apply only
against the document revision inspected by the plan. Recheck uniqueness before
committing the bounded, atomic file update.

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

Temporary-fixture tests must cover unnumbered, mixed, and duplicate-ID trees;
repeated titles; numbered children under unnumbered parents; task scope and Org
blocks; counts, filters, sorting, JSON, and optional-package UI fallbacks;
independent selection/editing of clashing tasks; canceled edits and stale drafts;
same-second timestamp collisions; guarded repair and unresolved references;
and exact preservation of unrelated source. Existing numeric and weekly-ID
behavior must continue to pass.

Deliver t0008 with parsing, browsing, source-addressed edits, `tb` assignment,
and the `tc` repair path together. Update command/format documentation when the
implementation ships. `to` generation, automatic `th` generation, custom task
states, and cross-file identity reconciliation are deferred. t0008 remains open
until implementation and verification are complete.
