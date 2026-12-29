# ORTASK(1)

## NAME

ortask.py - inspect and update org-mode TODO tasks in local Org files

## SYNOPSIS

```
ortask.py [<subcommand>] [<options>]
ortask.py [--interactive] --version
ortask.py add <title> [--parent ID] [--file FILE]
ortask.py apply [--template NAME] [--week WEEK] [--date YYYY-MM-DD] [--dry-run] [--file FILE]
ortask.py archive [<id>] [--file FILE]
ortask.py comment <id> <text> [--file FILE]
ortask.py done [--remove-blockers] <id> [--file FILE]
ortask.py help
ortask.py [--file FILE] import [REPOSITORY] [--dry-run] [--state all|closed|open] [--label LABEL] [--assignee LOGIN]
ortask.py [--file FILE] info [--file | --format FORMAT | --json]
ortask.py [--file FILE] init
ortask.py [--file FILE] list [--todo | --done | --all] [--root-only] [--items N] [--format FORMAT | --json]
ortask.py [--file FILE] log [--since WHEN] [--until WHEN] [--all] [--limit N] [--day-start HH:MM] [--format FORMAT | --json]
ortask.py open <id> [--file FILE]
ortask.py pull [<id>] [--dry-run] [--ours | --theirs] [--file FILE]
ortask.py push [<id>] [--dry-run] [--file FILE]
ortask.py repair [--dry-run | --fix] [--file FILE]
ortask.py [--file FILE] roadmap [ID ...] [--all] [--format plain|json | --json]
ortask.py show <id> [--org] [--file FILE]
ortask.py status [--file FILE]
ortask.py -i | --interactive [--file FILE] [list --todo | --done | --all]
```

## DESCRIPTION

**ortask.py** reads and edits Org task headings in a local org-mode file.
If a top-level `* Tasks` section exists, parsing is scoped to that subtree;
otherwise valid task headings are read from the whole file. By default it
prefers dedicated task files such as `tasks.org`,
`task.org`, or `NAME.task.org`, walking upward from the current directory before
falling back to compatibility names and unambiguous local Org files.
Tasks are Org headings with stable IDs such as
`t0001`, `t0001.1`, `tw26W24`, and `tw26W24.1`. See `--file` under
GLOBAL OPTIONS for the file resolution order.
The CLI creates and toggles `TODO`/`DONE`; shared workflow tools may also use
terminal `MOOT`, which list/show parsing treats as completed work. The former
`SUPERSEDED` spelling is deprecated: still parsed as terminal, never written.

When invoked with no subcommand, **list** is assumed. On `info`, `list`, and
`log`, `--json` is shorthand for `--format json`.

## SUBCOMMANDS

Subcommands are registered and documented alphabetically. Keep parser help,
dispatch tables, shell completions, and this reference in the same order.

### add

```
ortask.py add "Research storage formats"
ortask.py add "Determine CommonMark's suitability for FooProj" --parent t0003
```

Append a new top-level task heading to the `* Tasks` section.  The next
available ID is assigned automatically (zero-padded to 4 digits). With
`--parent`, add a child under an existing parsed task even if the file has no
`* Tasks` section.
If the file has no `* Tasks` section, `add` refuses to modify existing prose
files. It only bootstraps the section automatically for an empty dedicated task
file such as `tasks.org`, `task.org`, `todo.org`, or `*.task.org`.
If no task file is discovered and no `--file` is supplied, `add` creates
`tasks.org` in the current directory.
The new task gets a drawer recording when it was made and who reported it
(`t0062`), as does a task added in `orti`:

```org
** TODO t0070 Research storage formats
:PROPERTIES:
:CREATED: [2026-12-11 Fri 14:03]
:CREATED_TZ: -0800
:REPORTER: RobLa
:END:
```

`CREATED` is an inactive timestamp, as Org's own `org-expiry` writes it.
Org timestamps have no time zone, so `CREATED_TZ` records the UTC offset in
effect when it was written.
`REPORTER` is who the task is for on the requesting side; edit it like any
property. It comes from `[user] name` in `ortask.ini`, else `git config
user.name`, else the login name. Tasks without these properties stay valid.

**--parent** *ID*
:   Create a subtask under the given parent instead of a top-level task.
    The subtask ID is derived from the parent (e.g. `t0003.1`, `t0003.2`).
    *ID* may be an `lLINE` selector (see TASK ID FORMAT). A parent without an
    identifier first gets a `tb-` identifier in the same edit, and the child
    extends it (`tb-20261109-6K2.1`). The child goes at the end of the
    parent's Org subtree.

### apply

```
ortask.py apply
ortask.py apply --week 2026W26 --dry-run
ortask.py apply --date 2026-06-25
```

Instantiate the file's single top-level `* Template` subtree as new tasks under
`* Tasks`, substituting weekly placeholders (`twYYWNN`, `Month Day`, etc.) for a
target week. Existing tasks are left untouched. See `docs/templates.md` for
the placeholder set and insertion rules.

**--template** *NAME*
:   Template profile to apply. Defaults to `weekly`, currently the only
    supported profile.

**--week** *WEEK*
:   Target ISO week, e.g. `2026W26` or `26W26`. Defaults to the current week.

**--date** *YYYY-MM-DD*
:   Target date. Derives the ISO week when `--week` is omitted; when both are
    given the date must fall inside the week.

**--dry-run**
:   Print the Org content that would be inserted without modifying the file.

### archive

```
ortask.py archive
ortask.py archive t0007
```

With no ID, move every `DONE` task subtree to the stock Org archive path:
`tasks.org` becomes `tasks.org_archive`, `todo.org` becomes
`todo.org_archive`, and so on. `MOOT` and `SUPERSEDED` are not selected by the
default sweep. When a DONE parent and its descendants are all candidates, the
parent subtree is moved once. A DONE child of an open parent is archived on its
own.

With an ID, move only that task's whole subtree, regardless of its current
state. Archived roots become level-1 headings because the stock `%s_archive::`
location has no container heading. Ortask adds Org's standard archive-context
properties, including the time, source file, former outline path, category,
TODO state, and inherited tags.

New archives include an Org mode line and the source file's `#+TODO:` workflow
declaration. Existing declarations are merged so old and current workflow
keywords remain parseable. The destination is written first and restored if
the source write fails. Archived IDs remain reserved by later `add` commands.
Stock Org does not copy workflow declarations. Ortask does so to preserve
terminal states such as `MOOT` when Emacs opens the archive. Whether adding a
declaration to an existing archive should require confirmation is open
(`t0057`). Interactive archiving and custom archive destinations are also
open questions.

### comment

```
ortask.py comment t0001 "Reproduced on the second machine"
```

Add an attributed comment to a task (`t0063`). Comments are child headings
under the task's own `Comments` heading, which the first comment creates ahead
of any subtasks:

```org
** TODO t0001 Some task
Description.
*** Comments
**** RobLa [2026-12-11 Fri 14:20]
:PROPERTIES:
:AUTHOR: RobLa
:CREATED: [2026-12-11 Fri 14:20]
:CREATED_TZ: -0800
:END:
Reproduced on the second machine
```

The drawer is what tools read; the heading text is for people. `AUTHOR` comes
from the same place as `add`'s `REPORTER`. Comment text cannot contain an Org
heading. Comment headings carry no TODO keyword, so they are never tasks.
`orti` reads and adds comments from `[ Comments (N) ]` in the task workspace;
see [orti(1)](orti.md#comments).

### done

```
ortask.py done t0002
ortask.py done --remove-blockers t0002
```

Change a task's keyword from TODO to DONE.  Only the matched heading
line is modified; all other file content is preserved.

Dependencies are checked first (`t0056.4`); see
[dependencies](dependencies.md#completion-t00564). Org Edna would refuse to
complete a task with an unmet `BLOCKER`. At a terminal, `done` lists the
unmet blockers and asks whether to remove them from `ids(...)` and complete
the task, or cancel (the default, exit 1). Without a terminal it changes
nothing and exits 2, unless `--remove-blockers` is given. A prerequisite
that is `MOOT` satisfies Org, so it is only a warning without a terminal, and
a choice to remove, keep, or cancel at one. A `BLOCKER` that cannot be
evaluated stops the change (exit 2) until it is fixed. Open subtasks print a
note.

### help

Print the top-level command help. Bare `ortask.py` still defaults to `list`;
use `ortask.py help` or `ortask.py --help` to display the command inventory.

### import

From a Git checkout with a public GitHub remote:

```sh
ort import --dry-run
ort import
```

The command prefers a GitHub `origin` and otherwise uses the sole GitHub
repository among the fetch remotes. Specify `owner/repo` or a GitHub repository
or issues URL to select a source explicitly.

```sh
ort --file github.task.org import https://github.com/electorama/awt/issues --state open
```

The default destination is `tasks.org` at the Git worktree root, or in the
current directory outside Git. Override it with `--file` or `ORTASK_FILE`.
The destination must be new. By default, import includes open and closed issues.
Use `--state open` or `--state closed` to limit the import by state. Repeat
`--label` to require multiple labels, or
pass `--assignee LOGIN` to filter by assignee. Pull requests are skipped.

The command shows the issue-to-task mapping and preserves issue numbers where
the local ID is available. It stores GitHub links in the task properties and
descriptions as literal text. The issue's author and creation time become the
task's `REPORTER`, `CREATED`, and `CREATED_TZ`, converted to local time
(`t0060.5`). Issue comments become native comments (see `comment`) under the
task's `Comments` heading, with their text literal and two more properties:
`SOURCE_ID`, the GitHub comment ID, and `GH_URL`. Comments are read in one
repository-wide listing, and only when some selected issue has comments;
`--dry-run` does not read them. A deleted GitHub account appears as `ghost`. The API access is read-only and requires no
`gh` installation for public repositories. See
[GitHub issue sync](github-issues.md#files) for snapshot storage.

### info

**Status: implemented (`t0032`).**

```
ortask.py info
ortask.py info --file
ortask.py info --format json
```

Report what `ortask.py` knows about the active task file, and change nothing.

`ort info` answers about *a file*; `pmgr info` answers about *a project*. That
split follows the layering in `docs/architecture.md`, and it is the reason
`ort info` deliberately does **not** report a project name: the registry is the
project layer's subject, and two commands printing the same string would leave a
caller guessing which to call. Use `pmgr info --name` for that.

Output includes:

- **Task file** — the canonical path, and how it was found: `--file`,
  `$ORTASK_FILE`, or the upward walk (naming the directory the walk stopped in).
  `resolve_org_file()` returns a bare path today and will have to carry that
  provenance.
- **Tasks subtree** — the heading depth of `* Tasks` and the line range it spans.
- **Counts** — one total per state actually present, driven by
  `core.TERMINAL_STATES` rather than a second list of state names. Deprecated
  `SUPERSEDED` is in that set, so it is named like the others; a
  known state reported as an unlabelled "other" tells the reader nothing.
- **IDs** — which allocation schemes the file uses (numeric `tNNNN`, weekly
  `twYYWNN`) and the highest assigned ID in each.
- **Keywords** — the value of the file's first `#+TODO:`, `#+SEQ_TODO:`, or
  `#+TYP_TODO:` line, or "none declared". Having none is fine unless a heading
  uses `MOOT`; see `repair`.
- **Archive** — the stock archive path (`<file>_archive`), and whether it exists.

**--file**
:   Print only the canonical task file path, one line, and exit 0. Prints
    nothing and exits 1 when no file resolves. The single-field rules in
    `docs/projmgr.md` under "The single-field forms" apply here too: one bare
    line on stdout, silence on stderr, and mutually exclusive with `--format`.

**--format** *FORMAT*
:   `plain` (default) or `json`.

### init

```
ortask.py init
ortask.py --file example.task.org init
```

Create an empty dedicated task file containing exactly:

```org
#+TODO: TODO | DONE MOOT
* Tasks
```

The keyword line is optional in general, but it lets Emacs and other Org
readers treat `MOOT` as finished, so new files start with it (`t0023`). `add`
writes the same two lines when it sets up an empty dedicated file.

Without an override, `init` always targets `./tasks.org`; it does not walk
upward or select a generic Org file. `--file` and `ORTASK_FILE` may choose
`tasks.org`, `task.org`, `TODO.org`, `todo.org`, or a name ending in
`*.task.org`. The parent directory must already exist. A missing file is
created exclusively, an empty existing file is initialized, and a nonempty
file is refused without modification. Use `add` instead when the first task is
already known.

### list

Print tasks. With no flags, prints open tasks in indented plain text.

**--todo**
:   Show only open tasks (default).

**--done**
:   Show only completed tasks.

**--all**
:   Show all tasks regardless of state.

**--root-only**
:   Show only top-level parsed tasks, hiding subtasks. In a `* Tasks` file this
    means direct children of `* Tasks`; otherwise it means the shallowest parsed
    task heading level.

**--items** *N*
:   Limit output to the first *N* matching tasks.

**--format** *FORMAT*
:   Output format: `plain` (default), `json`, or `org`.

With `--json`, stdout contains an array of matching tasks in source order.
Each task includes `id` (null for a heading without an ID), `state`, `title`,
Org heading `level`, `priority` (A, B, C, or null), `tags` in source order,
the 1-based heading `line`, and nested `subtasks`. Both `tags` and `subtasks`
are arrays, including when empty. A readable file with no matching tasks
produces `[]` and exits successfully. An unresolved or unreadable file reports
an error on stderr and exits nonzero with empty stdout.

### log

```
ortask.py log --since today
ortask.py log --since 2026-08-21 --until 2026-08-22 --format org
ortask.py log --all --limit 20
```

Read the disposable activity log described in `docs/logging.md`. By default,
events are scoped to the resolved task file's registered project; an
unregistered file is matched by canonical path. `--all` reads every project
and does not require a local task file. Empty or missing logs produce no output
and exit successfully.

**--since**, **--until** *WHEN*
:   Inclusive start and exclusive end. `WHEN` accepts `today`, `yesterday`,
    `week`, `NNd`, `NNh`, `YYYY-MM-DD`, or an ISO timestamp. `week` begins at
    the current Monday workday boundary.

**--all**
:   Do not restrict events to the local task file or its registered project.

**--limit** *N*
:   Select the newest *N* matches, then print them chronologically.

**--day-start** *HH:MM*
:   Move named day boundaries and Org date grouping from midnight.

**--format** *FORMAT*
:   `plain` (default), unchanged source `json` lines, or grouped `org` output.

### open

```
ortask.py open t0002
```

Change a task's keyword from DONE back to TODO.

### pull

```
ortask.py pull t0012
ortask.py pull t0012 --theirs
```

Merge the GitHub issue linked by the task's `GH_ISSUE` into the task
(`t0060.3`). Only that issue is read, and only that task is written. Four
fields sync: the title, the state (`TODO` ↔ open, `DONE` ↔ closed as completed,
`MOOT` ↔ closed as not planned or duplicate), the description (the task's
leading fixed-width block, written by `import`), and labels (the heading's
tags; labels that are not valid Org tags, such as `needs review`, stay only on
GitHub). New GitHub comments are appended under the task's `Comments` heading,
matched by `SOURCE_ID`; comments never sync back.

Each field is compared with the issue's merge base, the values at the last
sync, kept in `$XDG_STATE_HOME/ortask/ext/gh/<owner>/<repo>/issues/<N>.json`
and seeded from the import snapshot. A field changed only on GitHub is
written to the task; one changed only locally is left for `push`. A field
changed differently on both sides is a conflict: `pull` prints the base,
local, and remote values, writes nothing, and exits 2. `--ours` keeps the
local value (for a later `push`), and `--theirs` takes GitHub's. Without a
merge base, every difference is a conflict. `--dry-run` prints the plan and
writes nothing.

Pull reads public repositories without credentials, and uses `GH_TOKEN` or
`GITHUB_TOKEN` when set.

Without an ID, `pull` syncs the file's scope (`t0060.4`), named by one line
that `import` writes at the top of the file:

```org
#+ORTASK_GITHUB: electorama/awt state=open label=bug assignee=robla
```

`state` is `open` (the default), `closed`, or `all`; repeat `label` to require
several; quote a value with spaces (`label='needs review'`). Batch pull reads
every issue changed on GitHub since the last batch pull, in one listing.
Linked tasks are merged as above, whatever the filter says, so an issue that
closes or loses a label still updates its task. An unlinked issue that matches
the filter becomes a new task at the end of `* Tasks`, numbered as `import`
numbers it. Others are ignored. A linked task with `:GH_SYNC: no` is left out
of batch pull and push; `pull ID` and `push ID` still act on it.

All clean changes are written in one atomic write. An issue with a conflict
is skipped and reported, its base is left alone, and the next batch pull
fetches it again; the exit status is 2. `--ours` and `--theirs` apply to every
conflict in the batch. A linked task in the archive file is reported when its
issue changes, but the archive is not written. `--dry-run` writes nothing,
including the record of when the last pull ran.

### push

```
ortask.py push t0012
```

Send the task's local changes to its linked GitHub issue (`t0060.3`): only
the synced fields whose value differs from the merge base. Labels that cannot
be Org tags are kept as they are on GitHub. Before writing, `push` reads the
issue and refuses if any synced field changed on GitHub since the base; run
`pull` first. GitHub has no conditional writes for issues, so a change made on
GitHub between that check and the write can still be overwritten. On success
the merge base becomes the issue as GitHub returns it. `--dry-run` lists the
fields that would be sent.

Push needs credentials: `GH_TOKEN` or `GITHUB_TOKEN`, else `gh auth token`
when the GitHub CLI is installed and logged in. It never publishes an
unlinked task.

Without an ID, `push` sends every included linked task whose synced fields
left their base, one issue at a time, each with the check above. Each issue's
base is updated as soon as its push succeeds, so after a partial failure a
rerun sends only what remains. Failures are listed and the exit status is 1.

### repair

**Status: implemented.** Reporting, the exit-code rule, and `--force` came with
`t0032`; the TTY rule with `t0043`. There are two automated fixes: the keyword
declaration (`t0023`) and clashing identifiers (`t0008`). A subtask ID that
does not extend its parent's is reported for manual editing. Bulk numbering of
tasks without identifiers (`--assign-ids`) is `t0004`.

```
ortask.py repair
ortask.py repair --force
ortask.py repair --dry-run
```

Scan the task tree for problems — duplicate IDs (compared with weekly
normalization, so `tw26W45` and `tw2026w45` clash), subtask IDs that do not
extend their nearest task ancestor's, and terminal states used without being
declared — then repair what it safely can, asking first. A heading without an
identifier is not a problem.

**Clashing identifiers.** The first occurrence in source order keeps its
identifier. Each later occurrence gets a `tc-` identifier: `tc-`, five random
base60 digits, and the old identifier without its `t` (`t0060` becomes
`tc-3Kx9a-0060`). Descendants whose identifiers extend the replaced one follow
it (`t0060.1` becomes `tc-3Kx9a-0060.1`); other descendants keep theirs. The
plan lists every heading it changes, with old and new identifiers, before
anything is written. It is applied only if the file is unchanged since it was
read. Org `:ID:` properties are never rewritten. A `--dry-run` and a later run
draw different random digits; the interactive prompt applies exactly what it
showed.

**Keyword declarations.** The `#+TODO:` line is optional. A file whose headings
use only `TODO` and `DONE` is clean without one. When a heading uses `MOOT`, or
deprecated `SUPERSEDED`, the file must declare that state terminal. Otherwise
Emacs and other Org readers see it as heading text, so `repair` reports it and
exits 2. Mentions in prose or inside `#+begin_`/`#+end_` blocks don't count.

The fix is shown as the exact line before anything is written:

- With no declaration, it adds `#+TODO: TODO | DONE MOOT` (plus `SUPERSEDED`
  only if a heading uses it) at the top of the file. It goes after any leading
  `#+` keyword lines and comments, such as `#+TITLE:` or a `-*- mode: org -*-`
  line. This is the one write outside `* Tasks`.
- With one compatible declaration (`TODO` active, `DONE` terminal, exactly one
  `|`), it appends the missing states to that line and leaves the rest of it
  alone.
- In every other case it suggests a manual edit, and `--force` changes nothing:
  several declaration lines, a malformed one, a needed state declared active,
  or headings that start with an all-caps word the new line wouldn't list
  (`NEXT`, `WAITING`). A file-level line replaces your global Emacs keyword
  list for that file, so it must not be added over keywords ortask can't see.
- When a `#+SETUPFILE` line is present, `repair` prints a note instead of a
  problem, because the setup file may declare the keywords.

`SUPERSEDED` headings also get a deprecation note suggesting `MOOT`. Notes go
to stderr and never change the exit code. Ordinary edits never add a
declaration; saving a `MOOT` edit in `orti` to a file without one says to run
`ort repair`. Accepted fixes are logged as `ort repair` events.

The contract matches `projmgr.py repair` exactly; the two verbs differ only in
subject, one a task file and one a registry.

**(no flag)**
:   Report every problem, then prompt before each fix and apply only what was
    confirmed. Problems with no automated fix need no TTY.

**--force**
:   Apply every available fix without prompting, and say so when there was
    none to apply. When a fix needs confirming and none can be asked for — no
    TTY, no `--force` — `repair` refuses and exits 1 rather than hanging on a
    prompt or silently deciding to write. That refusal is conditional on having
    a fix to offer: a run that can only report must stay usable from a script.
    See "Asking first" in `docs/projmgr.md`; the rule is shared.

**--dry-run**
:   Report and stop. Never prompts, never writes.

Exit status is 0 when no problems are found, 2 when problems remain once the
command finishes, and 1 when the file cannot be read. A run that fixes
everything exits 0; one that fixes some exits 2, because something is still
wrong. `--dry-run` fixes nothing, so any problem leaves it at 2.

> This replaces the earlier behavior where bare `repair` exited 0 with problems
> outstanding while `--dry-run` exited 2 — the same condition reported two ways.

### roadmap

```sh
ort roadmap t0061
ort roadmap t0056 t0061 --all --format json
ort roadmap
```

Report a work order within the selected Org file. Each step gives the task
state and the immediate tasks that need it. Shared prerequisites appear once.
The planner visits explicit `ids(...)` prerequisites in their listed order
and then subtasks in outline order, at every level. A single named goal
appears last. Multiple named goals are visited in argument order, with
prerequisites still preceding their dependents.

With no IDs, use open tasks with a direct `:goal:` tag. Visit those goals by
priority cookie and then task ID, and count open tasks outside the result.
A parent goal's tag does not make its descendants goals.

Finished prerequisites are omitted by default, along with the branches
below them. The summary counts each omitted finished prerequisite once.
Use `--all` to include and follow them. **Working default (Codex):** use
explicit blockers and subtask links for the roadmap. `ORDERED` sibling
semantics remain a separate policy choice.

Unresolved or ambiguous Org IDs, unsupported blocker metadata, and cycles
make the result incomplete. The command prints the identifiable steps and
warnings and exits with status 2. Missing goal selectors or unreadable files
exit with status 1. Complete reports exit with status 0. JSON output contains
`complete`, `goals`, `steps`, `warnings`, `omitted_finished`, and
`not_on_roadmap` (a count for the project view, null for explicit goals).

### show

```
ortask.py show t0001
ortask.py show --org t0001
```

Print a single task by ID, laid out as `orti`'s Comments view shows it: a
heading line with state, priority, and tags; who reported it, when, and its
GitHub issue; any planning line; the description without fixed-width `: `
prefixes; its subtasks; every comment (`t0063`) with author and time; and its
local notes. On a terminal, text wraps to its width; through a pipe, lines are
printed whole, so `ort show t0001 | less` reads the whole task.

`--org` prints the task's Org subtree exactly as the file has it, properties
drawers, comments, and all, and nothing else. Use it to paste into Emacs, to
diff, or from scripts.

A task's own `Local notes` child heading holds Org-only notes (`t0060.5`).
Import never writes there, and sync will never publish it, which keeps local
notes apart from an imported description and from comments. Write it by hand
or with the external editor; it may contain subheadings.

Without `--org`, a read-only Dependencies section follows the task
(`t0056.1`). It reports
`ready`, `blocked`, or `unevaluated`, explains unmet or unresolved prerequisites,
and lists prerequisites and reverse dependents with source line numbers.
References resolve Org `:ID:` values within the same file, including headings
outside `* Tasks`; heading IDs such as `t0001` are separate identifiers.

The supported `BLOCKER` form is Org Edna's `ids(id1 id2)`, with an optional
`!done?`. Completion follows the file's
declared terminal keywords, or only `DONE` without a declaration. Unknown or
duplicate IDs, cycles, malformed drawers, unresolved external keyword settings,
and unsupported expressions are `unevaluated`. See `docs/format.md` for examples.

Open subtasks and unfinished `ORDERED` predecessors are informational:
structural blocking is off and has no CLI setting yet. This command never
edits properties or enforces completion. The interactive UI's dependency
display (`t0056.2`) also opens related task workspaces from its Dependencies
screen, which also stages blocker edits (`t0056.3`). Completion enforcement
is tracked in `t0056.4`.


### status

```
ortask.py status
```

Report the GitHub sync state of each linked task in the file's scope
(`t0060.4`), from local files only; it makes no network requests. Each line
is one of `up to date`, `ahead` (local changes not yet pushed), `behind`
(GitHub values seen by a pull but not merged), `ahead, behind`, `conflict`,
`excluded` (`:GH_SYNC: no`), or `no base`, with the fields involved. The first
line names the repository, the filter, and when the last batch pull ran.

## GLOBAL OPTIONS

**--version**
:   Print the shared ortask version and exit before looking for a task file
    or opening the interactive menu. Available as `ort --version` and
    `orti --version`.

**--file** *FILE*
:   Org file to operate on. Default resolution order:
    1. `--file` itself wins over all automatic discovery
    2. `ORTASK_FILE` environment variable
    3. From the current directory upward, nearest directory first:
       `tasks.org`, then `task.org`
    4. In the same upward walk: exactly one `*.task.org`; multiple matches in
       one directory are ambiguous. This tier is preferred over generic
       `*.org` files such as `foo.org`.
    5. Compatibility names in the same upward walk: `TODO.org`, exactly one other
       `TODO*.org`, then `todo.org`
    6. Exactly one generic `*.org` in the original current directory only

    Ambiguous tiers produce an error instead of silently choosing
    alphabetically. `import` and `init` choose their output paths without
    existing-file discovery. `log --all` needs no task file because it reads
    the registry-wide activity stream.

**-i, --interactive**
:   Open the shared `taskui` task menu for the resolved local Org file instead of
    listing tasks. This bypasses the global project registry and uses the same
    file lookup rules as other `ortask.py` commands.

    The menu starts on open tasks, the same selection `list` makes by default: a
    task file is mostly finished work, and the reason to open it is what is
    left. `C-t` cycles visibility through `all -> TODO -> DONE+` and `v` opens
    the filter and sort screen, so the other states are one keystroke away.

    `list`'s state flags also reach the menu when both are given —
    `ortask.py -i list --all` starts showing every state, and `--done` starts on
    terminal ones. See [orti(1)](orti.md) for views and keybindings.

## TASK ID FORMAT

The full specification is `docs/identifiers.md`. Numeric IDs are preferred;
they are assigned sequentially and never reused:

| Level    | Format       | Example  |
|----------|--------------|----------|
| Top-level| `t` + 4 digits | `t0001`  |
| Weekly   | `tw` + week    | `tw26W24` |
| Unnumbered, first edited | `tb-` + b1060time (UTC) | `tb-20261109-6K2` |
| Conflict repair | `tc-` + 5 base60 digits + old ID without `t` | `tc-3Kx9a-0060` |
| Hash (accepted, not generated) | `th-` + lowercase hex | `th-0a1b2c` |
| Subtask  | parent + `.N`  | `t0001.3`|
| Nested   | parent + `.N`  | `t0001.3.1` |

A task heading does not need an identifier. `** TODO Buy supplies` is a task,
listed with its `lLINE` selector (`l42`) in place of an ID. The first ortask
edit that changes such a task (a state, title, body, or priority change, or
adding a subtask under it) inserts a `tb-` identifier in the same write.
Viewing it does not. Two `tb-` identifiers made in the same second differ by
five random base60 digits (`tb-20261109-6K2-3Kx9a`).

**Line selectors.** Every command that takes an *ID* also accepts `lLINE`,
the 1-based line of a task heading, as `less` and `vi` count it: `ort show l42`,
`ort done l42`. It is a transient selector for the file as it is now, never
written into a heading. A line that is not a task heading is "task not found".

**Clashes.** An identifier shared by two headings is ambiguous. Commands refuse
it, list the matching lines, and suggest `lLINE` or `ort repair`. Lists mark
such tasks as `t0060!l42`.

IDs appear immediately after the TODO keyword (and optional priority
cookie) in the org heading:

```
** TODO t0005 Some task title
** TODO tw26W24 Promote this week's episode
** TODO [#A] t0006 Urgent task with priority
** DONE t0001.2 Completed subtask       :research:
```

Weekly IDs are for recurring week-scoped work. Accepted week forms are
`tw26W24`, `tw26w24`, `tw2026W24`, and `tw2026w24`; command input may
omit the `tw` prefix, so `ortask.py show 26W24` resolves to `tw26W24`.
Two- and four-digit year forms compare as the same week for lookup, so
`ortask.py show 2026w24` also resolves to `tw26W24`.

## OUTPUT FORMATS

### plain (default)

```
[DONE] t0001 Initialize LLMs in this directory
  [DONE] t0001.1 ChatGPT/codex
  [DONE] t0001.2 Gemini
  [DONE] t0001.3 Claude
[TODO] t0002 Build tool that updates this TODO list
[TODO] t0003 Find core links for jobhunt
```

### json

```json
[
  {
    "id": "t0001",
    "state": "DONE",
    "title": "Initialize LLMs in this directory",
    "level": 2,
    "subtasks": [
      {"id": "t0001.1", "state": "DONE", "title": "ChatGPT/codex", "level": 3},
      {"id": "t0001.2", "state": "DONE", "title": "Gemini", "level": 3},
      {"id": "t0001.3", "state": "DONE", "title": "Claude", "level": 3}
    ]
  },
  {"id": "t0002", "state": "TODO", "title": "Build tool that updates this TODO list", "level": 2},
  {"id": "t0003", "state": "TODO", "title": "Find core links for jobhunt", "level": 2}
]
```

### org

Re-emits matching tasks as valid org-mode headings (useful after
filtering with `--state` or `--root-only`).

## FILE MODIFICATION

Write operations (`add`, `apply`, `archive`, `done`, `import`, `init`, `open`,
`repair --fix`)
follow these rules:

- Edits touch only selected task headings, inserted task headings, or the
  `* Tasks` subtree when a command explicitly inserts there; all other content
  is preserved.
- For state changes, only the matched heading line is rewritten.
- For `add`, the new heading is appended at the end of the task subtree
  (or after the last sibling under the parent for subtasks).
- For `import`, the task file is created exclusively after the initial
  snapshot is written.
- For `init`, a missing file is created exclusively; only an existing empty
  dedicated task file may be replaced.
- For `archive`, complete subtrees move to the adjacent `.org_archive` file;
  both replacements are atomic and the archive write is rolled back if the
  source replacement fails.
- For `repair --fix`, only lines with detected problems are rewritten.
- Existing-file replacements go to a temporary file first, then atomically
  replace the original.

## EXIT STATUS

- **0** — success
- **1** — task ID not found, invalid arguments, or file not readable
- **2** — `repair --dry-run` found problems (with details on stderr)

## EXAMPLES

List open tasks:
```
./ortask.py list --todo
```

Add a task, automatically assinging it a task number:
```
./ortask.py add "Write tests for FooProj"
```

...and mark it done (assuming it was assigned "t004"):
```
./ortask.py done t0004
```

Get JSON for scripting:
```
./ortask.py list --format json | jq '.[] | select(.state == "TODO") | .title'
```

Preview "repairs" without changing the file ("repairs" are making the file adhere to ortask.py norms):
```
./ortask.py repair --dry-run
```

Fix ortask.py incompatibilities (e.g. adding ortask.py IDs where missing):
```
./ortask.py repair
```

## BASH COMPLETION

Source the bundled completion script for subcommands, options, and task IDs:

```sh
source /path/to/ortask/misc/ortask.completion.sh
```

The script registers completion for `ortask.py`, `./ortask.py`, the common
`ort` alias, `projmgr.py`, `./projmgr.py`, the `pmgr`/`ptui` aliases, and the
`cdproj` shell function from `misc/cdproj.func.sh`. For example,
`ortask.py ad<Tab>` and `ort ad<Tab>` complete to `add`, while `pmgr -<Tab>`
includes `-i` and `--interactive`. For `ort show t00<Tab>`, Bash offers
matching task IDs, including completed tasks and subtasks. It uses the same
file selection as `show`, including `ort --file FILE show` and `ORTASK_FILE`.
`cdproj <Tab>` and `pmgr rm <Tab>` complete
registered project names; see `docs/projmgr.md` for how. A Debian package can
install the same file under
`/usr/share/bash-completion/completions/`.
