# projmgr.py

`projmgr.py` is the project-layer command for the ortask suite. It is distinct
from `ortask.py`: `ortask.py` operates on one local Org task file, while
`projmgr.py` manages a registry of projects and their Org task files across the
filesystem. Registered subcommands, help output, completions, and
command-reference sections remain alphabetical.

The intended aliases are `pmgr` for the command and `ptui` for its interactive
form, `projmgr.py -i`. `pmgr` with no subcommand shows help, as `ort` does.

This command was named `orgmgr.py` (`orgm`) until 2026-08-19. `projadd`
survives as a deprecated alias for `add`. `migrate` converts legacy private
directory files into the registry index; it no longer dispatches to `init`.
The former `doctor` alias is obsolete and is not accepted; use `repair
--dry-run` for read-only diagnosis.

Current verb set: `add`, `cdproj`, `info`, `init`, `list`, `log`, `migrate`,
`repair`, `rm`, `set-dirs`.

On `info`, `list`, and `log`, `--json` is shorthand for `--format json`.

## Registry Model

`docs/projects.md` is the source of truth for the registry model: what marks a
directory as a project, why the registry is symlinks rather than a scan, what
may live in a registry entry, and why a task file is optional. This section
records only what `projmgr.py` needs in order to find it.

`ortask.ini` stores the registry directory path:

```ini
[projects]
registry = ~/Projects
```

Config location honors `$XDG_CONFIG_HOME`:

```text
$XDG_CONFIG_HOME/ortask/ortask.ini
~/.config/ortask/ortask.ini
```

Resolution order is `--registry`, then `[projects] registry`, then `~/Projects`.
The old `[projects] projdir` key and `projtui.ini` are obsolete; tools no longer
read them.

Example registry layout:

```text
~/Projects/
  atlas/
    atlas      -> /home/alex/src/atlas
    tasks.org  -> /home/alex/src/atlas/tasks.org
  newsletter/
    newsletter          -> /home/alex/work/newsletter
    newsletter.task.org -> /home/alex/work/newsletter/newsletter.task.org
```

The registry is inspectable with ordinary shell tools. `projmgr.py` is a
convenience layer over that directory, not a database owner, and must stay
correct when the registry is edited by hand.

## `-i`, `--interactive`

`projmgr.py -i` opens the interactive project browser for the configured
registry. It uses the same registry resolution as `list`: `--registry`, then
`[projects] registry`, then `~/Projects`.

```sh
projmgr.py -i
projmgr.py --registry ~/Projects -i
pmgr -i
```

`ptui` is the short alias. The browser shows the project list first using the
same highlight-bar selector as task lists when a TTY is available;
non-interactive runs keep the numbered fallback. It is built from the same
project list `cdproj` shows, but it identifies itself as `Project navigator`,
labels its rows `PROJ`, and shows priority, open-task count, and description.
The highlighted row's canonical directory and task file remain in the summary
line — see "Telling the two lists apart" below. Selecting a project opens that
project's Org task file; a project with no task file says so and stays put. Task
views show TODO and DONE rows by default; use `C-t` inside the task menu to
cycle visibility through `all -> TODO -> DONE`, or start with:

```sh
projmgr.py -i --todo-only
```

### Committing what the navigator saved

When the navigator exits, it offers to commit each file it saved during the
session — `projects.org`, and any task file edited from a project — grouped by
git work tree, using the same one-prompt question and editable message as
`add` (`commit FILES in DIR?`). Only those
files go into the commit (`git commit -- PATHS`), with the message
`Update FILES (pmgr -i)`. Files outside git, or saved back unchanged, are not
offered. `pmgr -i --commit` commits without asking; `pmgr -i --no-commit` never
asks. Without a terminal it does not ask or commit.
Working default (Claude, 2026-12-06): offer at exit rather than on each save;
RobLa has not ruled on this.

`ptui` now uses optional Org priority and description metadata from
`projects.org` as a project-steering dashboard. Its default order is priority
then project name; press `s` to cycle Priority, Alphabetical, and Modified
(newest task file first) without rewriting the index. Shift-Up/Down adjusts
project priority through
`unset -> C -> B -> A` in one session buffer; `C-/`, `C-r`, and `C-s` provide
undo, redo, and an exact-preimage-checked save. Dirty exit offers Save, Discard,
or Continue Editing, and `#projects.org#` preserves crash-recovery data.
The session polls `projects.org`: external writes refresh a clean project list,
while a dirty list merges changes to disjoint project sections in memory and
keeps the result dirty until `C-s`. Differing changes to one section open a
named Reload/Retry/Continue conflict view without overwriting either version.
Press `m` to edit priority, description, the task-file mirror, and custom
directories in one compact, preimage-checked workspace. A stale `TASK_FILE`
mirror is marked in the row and explained with recorded and resolved paths;
refreshing it remains an explicit workspace edit.
Registry symlinks remain authoritative for project membership and task-file
resolution. See [`docs/ptui.md`](ptui.md) for the full specification, metadata
shape, sort semantics, safety rules, and delivery order.

## `add`

**Status: implemented (`t0050`, `t0051`, `t0053`).**

`projmgr.py add` registers exactly one project: a registry subdirectory of
symlinks, and a section in the registry index for the project to keep its
settings in. `projects.org` is pmgr's own file and `add` maintains it, writing
the section named after the project being registered. Org task content is
`ortask.py`'s, and `add` does not touch it. `docs/projects.md` is the model.

```sh
projmgr.py add                                   # the project you are in
projmgr.py add --yes                             # -y; register without asking
projmgr.py add ~/work/newsletter --name newsletter
projmgr.py --registry ~/Projects add ~/src/atlas
projmgr.py add ~/src/atlas --file tasks.org
projmgr.py add ~/src/atlas --dry-run
projmgr.py add --commit                          # also commit it, if the registry is in git
projmgr.py add --priority A                      # [#A] on the new section; else asked
```

Behavior:

1. Resolve the registry (`--registry` > `[projects] registry` > `~/Projects`).
2. Resolve the project directory. With no argument, walk upward from the current
   directory for the nearest ancestor holding a task file or a VCS directory —
   so running it from `~/src/atlas/docs` registers `~/src/atlas`. An explicit
   path is taken literally and walks nothing.
3. Resolve the task file from `--file` or by the shared local task-file
   discovery convention in `docs/format.md`. A missing or ambiguous task file
   does not block registration; ambiguity produces a warning and `--file` can
   resolve it later.
4. Create `<registry>/<name>/`, where `name` is `--name` or the project
   directory basename.
5. Create a project symlink named after the real project directory.
6. If a task file was found, create a task-file symlink named after that file.
7. Show the whole plan and ask, unless `--yes` was given.
8. Write the project's index section, when `<registry>/projects.org` exists
   and holds no section for `name`: a `* NAME` heading, a `:PROPERTIES:` drawer
   carrying an empty `DESCRIPTION` and a `TASK_FILE` mirror of the task file
   just linked, and a `** Directories` stack. The write is atomic and appends
   only that section.

An existing `<registry>/<name>/` is an error unless `--force` is given. `--force`
repoints the known symlinks but leaves unrelated contents alone. Registration
never fails for want of a task file: the project symlink alone is what makes a
registry entry a project. It also never guesses among ambiguous Org files.

### Asking first

`add` creates a registry entry, two symlinks, and an index section. Undoing that
costs a `pmgr rm` and a hand edit of `projects.org`, so the command shows the
whole plan and asks `register this project? [y]es, [N]o`, defaulting to No.
Declining writes nothing and exits 1.

The confirmation, `--dry-run`, and the summary printed after a successful
register all render one description of the plan, so what you are asked about is
what happens.

**`-y`, `--yes`** answers the question in advance, for scripts and for anyone
who does not want to be asked. With no terminal to ask at and no `--yes`, `add`
refuses and exits 1 rather than registering unattended — the same shape as
`repair`'s rule, and for the same reason.

The plan names the directory being registered **and why that directory**: it
holds a version-control directory, it holds a task file, or nothing at or above
it holds either and `add` settled for where you are standing. That last case is
the one that misfires — a project whose `git init` has not been run yet leaves
its parent looking like nothing in particular, and the subdirectory you happen
to be in gets registered under its own basename. It used to be the silent case,
because the line `add` printed about its choice only appeared when the root
differed from `$PWD`.

### Priority

`add` sets the project's priority on the `projects.org` section it writes:
`--priority A|B|C|none`, or, when omitted at a terminal without `--yes`, it asks
`project priority? [A], [B], [C], or Enter for none` before the confirmation.
The plan then names the heading, for example `'* [#A] atlas'`. Any other answer
aborts with exit 1. When no section is written (the index already has one, or
is unavailable), it does not ask, and an explicit `--priority` only warns.

### Committing the registration

When the registry is inside a git work tree, `add` can commit what it just
wrote: the `<registry>/<name>/` entry and, if it was written, `projects.org`.
It commits with `git commit -- PATHS`, so anything else already staged stays
staged and out of the commit. The message is `Register project 'NAME' (pmgr
add)`.

- **`--commit`** commits without asking. Outside a git work tree it warns and
  the registration still succeeds.
- **`--no-commit`** never commits and never asks.
- With neither, `add` asks at a terminal, and the question and the message
  are one prompt: the proposed message sits on the line, already editable.
  Enter commits with whatever the line says; Esc, or emptying the line,
  commits nothing. Without prompt_toolkit the message cannot be edited in
  place, so `add` prints it and asks `[y]es, [e]dit message, [N]o` instead,
  defaulting to No. `--yes` alone, or no terminal, does not commit.

A failed commit is a warning; the registration has already happened.
Working default (Claude, 2026-12-06): ask only at a terminal, never commit
unless asked, and with line editing let Enter commit, since Enter also accepts
the edited message; RobLa has not ruled on these defaults. RobLa asked
(2026-12-06) that the message be editable in the same prompt as the question.

### What it writes

The section looks like this, and is ordinary Org that a person is expected to
edit:

```org
* atlas
:PROPERTIES:
:DESCRIPTION:
:TASK_FILE: ~/src/atlas/tasks.org
:END:
** Directories
   - ~/src/atlas
```

`Directories` starts as the project's effective stack: the entries from its own
`* Directories` section when the task file has one, resolved and written as `~`
list items, and the project root alone otherwise. The index wins outright over
a project's own list, so starting from anything narrower would shrink the stack
`cdproj` was already producing. Writing the section moves where the stack is
kept, not what it is — and from then on the index is the copy that counts, so
later edits to the project's own `* Directories` no longer take effect.
`DESCRIPTION` is written empty as the slot a person fills in; `TASK_FILE` is
left out when the project has no task file, and stays the non-normative mirror
`docs/config.md` describes.

A section that already exists is left as it stands — priority cookie,
description, and recorded directories included — so `--force` repoints symlinks
without disturbing settings. A registry with no index at all is not an error:
the symlinks are still written, the index step is skipped, and `add` reports
that it was, which keeps `add` usable before `pmgr migrate` as
`docs/projects.md` requires. `--dry-run` reports the section it would add
alongside the links, and never prompts. `pmgr repair` writes the same section for projects
registered before `add` did.

## `cdproj`

`projmgr.py cdproj` writes a selected project's directory stack to a file for the
`cdproj` shell function in `misc/cdproj.func.sh` to apply to the calling shell.
See `docs/cdproj.md` for the whole design.

```sh
projmgr.py cdproj --out FILE [PROJECT]
projmgr.py --registry ~/Projects cdproj --out FILE [PROJECT]
```

Options:

- `PROJECT`: optional name of a registered project to resolve immediately
  without launching the picker. The match is exact; TAB completes it from the
  registry, see "Shell completion" below.
- `--out FILE`: required. The only result channel.
- `--registry PATH`: override the resolved registry.

The output file has exactly one meaning: the directory stack the calling shell
should have afterwards, one absolute path per line, top entry first. It is never
a mode header and never a file to edit, so the shell function only ever reads a
list of directories.

Behavior:

- `↵` writes the highlighted project's stack and exits 0.
- `e` edits a directory list in `$VISUAL`/`$EDITOR` and returns to the picker.
- `Esc`/`q` exits nonzero, leaving FILE untouched.

A project's stack comes from a `Directories` section in either the project's
own Org task file or the private list in the registry. When both define one, the
private list wins outright and sets the order; any directory the project's list
has and the private list lacks is reported on stderr as a warning, without
changing the stack or the exit status. With neither, the stack is the project
root alone. Resolving or editing the private list requires a migrated registry
index and never falls back to a legacy file.

`cdproj` reads the project's Org content and never writes it. The picker may
initialize or open one project section in an already-migrated registry index
when explicitly asked to edit the private list.

## `help`

`pmgr help` prints general command help. `pmgr help report` prints a short
list of commands for exploring a report. If you pass `--registry DIR`,
the report and navigator examples include that registry.

## `info`

**Status: implemented (`t0032`).**

`projmgr.py info [PROJECT | DIRECTORY]` reports the resolved project context —
what the registry knows about one project — and changes nothing.

```sh
projmgr.py info                       # infer the project from $PWD
projmgr.py info atlas                 # by registered project name
projmgr.py info ~/src/atlas           # by project directory path
projmgr.py info --name                # print only the project name
projmgr.py info --path                # print only the project directory
projmgr.py info --file                # print only the task file path
projmgr.py info --format json         # machine-readable
```

### Selecting the project

The optional argument is a registered project name or a filesystem path. A name
that matches a registry entry wins; otherwise the argument is treated as a path.
With no argument, `info` resolves the project the way `add` does — it walks
upward from `$PWD` with `manager.project_root_for`, then matches that root
against the registry.

Three outcomes are distinct and must stay distinct, because callers act on them
differently:

| Outcome | Exit | stdout |
|---|---|---|
| One project matched | 0 | the report, or the single field |
| No project matched | 1 | nothing |
| The path matched more than one entry | 1 | nothing |

### The single-field forms

`--name`, `--path`, and `--file` exist for shell prompts, window titles, and
scripts. That use imposes rules the full report does not need:

- **Print one line to stdout, and nothing else, ever.** No label, no trailing
  commentary, no `~` collapsing (a path here is meant to be used, not read).
- **Say nothing on stderr when there is no answer.** A `PS1` that prints
  `no project matched` on every `cd /tmp` is unusable. Diagnose through the exit
  status alone; the full report is where a human goes to find out why.
- **They are mutually exclusive with each other and with `--format`.** Declare
  them in one `argparse` mutually exclusive group so a second flag is a usage
  error rather than a silent precedence rule nobody can predict.

`--name` prints the registry entry name — the `<registry>` subdirectory, which
is also the `projects.org` heading. `--path` prints the real project directory
(`manager.real_project_path`), resolved through the entry symlink. `--file`
prints the canonical task file (`manager.canonical_org_file`); a project with no
task file has no answer, so that is the no-match case, exit 1.

### The report

`--format plain` (the default) prints:

- **Project** — the registry entry name.
- **Directory** — the real project path, collapsed to `~`.
- **Task file** — the canonical task file, and whether the entry's link agrees
  with discovery (`manager.task_file_mirror_mismatch`).
- **Registry** — the registry location and this project's index heading as the
  index actually spells it, with its priority cookie if it has one
  (`* [#A] ortask`). Report the heading only when one was read: a project with
  no section, or a registry with no index at all, has no heading, and printing
  a plausible reconstruction of one invites a reader to go looking for a line
  that is not there.
- **Directories** — which source defines the stack and how many entries it has,
  or `unknown` when the index could not be read. "No directories" and "could
  not tell" are different answers and must print differently: an unmigrated
  registry has no readable stack, and reporting `none` there states as fact
  something `repair` correctly calls a problem.
  Name the source with the words the rest of the suite uses: **`private`** for
  the section in the registry index and **`project`** for the one in the task
  file, matching `manager.DirectorySource.label` and "Which list wins" in
  `docs/cdproj.md`. Do not introduce a third word for this.
- **Tasks** — open and completed top-level counts, from the same
  `manager.ProjectSnapshot` the navigator uses, so `info` and `ptui` cannot
  disagree.

`--format json` prints the same fields as one JSON object with those names
lowercased, so a caller never has to parse the plain form. "The same fields"
includes the same *absences*: whatever the plain form reports as unreadable or
unknown is `null` in JSON, never a zero. JSON is the form a script trusts
without a human reading it, so it is the worse of the two places to guess.

### What `info` is not

`info` is read-only and reports; `repair` diagnoses and can fix. Anything that
is *wrong* rather than merely true belongs in `repair`, so that a script can
rely on `info` never having an opinion.

## `init`

`projmgr.py init` records the registry path in `ortask.ini`. It writes nothing
else.

```sh
projmgr.py init --registry ~/Projects
projmgr.py init --dry-run
```

Behavior:

- Use `--registry` when provided.
- Otherwise keep the existing `[projects] registry` value when present.
- Otherwise record the default `~/Projects`.
- Write only `ortask.ini`, atomically.

This was called `migrate` until 2026-08-19, when it had not migrated anything
for two months — `projtui.ini` and the `projdir` key were removed long before.
Task `t0026.2` reclaimed that name for a real data migration; it did not change
`init`.

## `list`

`projmgr.py list` lists all projects in the registry, one line each: the
project's name, how much open work it has, and where it lives. `--verbose`
expands that into the top-level tasks within each project. It shows each Org
file as a resolved path, with `$HOME` collapsed to `~` when possible.

The summary is the default because a registry is a place to choose from. Every
project's task rows at once is a screenful per project, which buries the choice
the command exists to support; `--verbose` is there for when the tasks
themselves are the point.

```sh
projmgr.py                         # show help
projmgr.py help                    # show help
projmgr.py -i                      # open the interactive project browser
projmgr.py list
projmgr.py list --verbose                  # -v; the top-level tasks as well
projmgr.py --registry ~/Projects list
projmgr.py list --all
projmgr.py list --json
projmgr.py list --format names
```

Options:

- `-v`, `--verbose`: list each project's top-level tasks under its summary
  line, which is what `list` printed before the summary became the default.
- `--all`: include top-level `DONE` tasks as well as open ones. In the summary
  form the count then says what it is out of — `1 open of 2` — since the number
  of listed tasks and the number of open ones have stopped agreeing.
- `--format plain|json|names`: `names` prints one bare project name per line and
  nothing else, skipping task-file parsing. It exists so shell completion can
  ask for the registry's contents instead of globbing it — the marker rule that
  decides what counts as a project lives in Python, and a glob would offer the
  registry's own README and notes directories as if they were projects. See
  "Shell completion" below.

A project with no task file is listed with its project directory and
`(no task file)` in place of a count or task rows; a broken or ambiguous entry
is listed with its warning. See `docs/projects.md` for why.

Summary columns are sized from the listing itself, so one long project name
widens the table rather than pushing its own row out of line. A note standing
in for a count is allowed to overflow instead: one broken project should not
pad every other row out to the width of its complaint. The name column starts
at the width the interactive navigator uses, so a project sits in about the
same place on either surface.

Example plain output:

```text
Registry: ~/Projects

atlas           3 open          ~/src/atlas/tasks.org
newsletter      1 open          ~/work/newsletter/newsletter.task.org
dotfiles        (no task file)  ~/src/dotfiles
```

Example `--verbose` output:

```text
Registry: ~/Projects

atlas  ~/src/atlas/tasks.org
  [TODO] t0001 Draft release notes
  [TODO] t0002 Verify upgrade instructions
```

Discovery rules:

- Resolve the registry from `--registry`, then `[projects] registry`, then
  `~/Projects`.
- Read only immediate subdirectories of the registry.
- Skip hidden directories, and any subdirectory that is not a project entry —
  see the marker rule in `docs/projects.md`.
- Prefer a `.org` symlink/file inside the project registry subdirectory.
- If no task-file link resolves, run task-file discovery in the linked project
  directory. A candidate qualifies if it has a `* Tasks` section or contains
  parseable task headings.

Task selection rules:

- Parse the selected Org file with the shared ortask parser.
- Show only root-level parsed tasks. In a `* Tasks` file this means direct
  children of `* Tasks`; otherwise it means the shallowest parsed task heading
  level.
- Show only `TODO` tasks by default.
- With `--all`, include top-level `DONE` tasks too.
- Warn per project, rather than crashing, for unreadable files, files with no
  parseable task headings, or duplicate task IDs.

### JSON report

`projmgr.py list --json` and `projmgr.py list --format json` emit an array with
one record per registered project. Each record has the registry name in
`project`, an absolute `path` (the project directory when known, otherwise the
registry entry), and an absolute, resolved `file` when the task-file path is
known. Otherwise `file` is `null`. Project `priority` and `description` come
from `projects.org` and are `null` when absent. An optional `metadata_warning`
reports issues reading that metadata.

`tasks` uses the [`ort list --json` task record](ortask.md#list). The registry
lists top-level tasks with `subtasks: []`. Pass a record's `file` to
`ortask.py --file FILE list --json` for nested tasks and their source lines.

Each project has a `status`:

| Status | Meaning |
| --- | --- |
| `ok` | The source has parseable tasks and unique IDs where present. Filters can leave `tasks` empty. |
| `no_task_file` | The registered project has no task file. |
| `empty` | The selected file is readable and has no parseable task headings. |
| `unreadable` | The selected file could not be read or decoded as UTF-8. |
| `broken` | A broken or ambiguous registry entry prevents selecting a usable source. |
| `duplicate_ids` | The source contains clashing IDs, listed in `clashing_ids`. Matching tasks remain available by source line. |

`warning`, when present, is a human-readable task-source diagnostic. The
command exits successfully after reporting per-project statuses, so consumers
can use the available sources and identify gaps in the report.

## `log`

`projmgr.py log` reads the registry-wide disposable activity stream. It never
uses events as project or task state.

```sh
projmgr.py log --since today
projmgr.py log --project newsletter --limit 20
projmgr.py --registry ~/Projects log --format json
```

`--project NAME` narrows the default all-project view. `--since` and `--until`
accept `today`, `yesterday`, `week`, `NNd`, `NNh`, a date, or an ISO timestamp;
the end is exclusive. `--day-start HH:MM` shifts workday boundaries, and
`--limit N` selects the newest matches while preserving chronological output.
Formats are `plain`, byte-preserving `json`, and date-grouped `org`. A missing
log directory or no matches is successful empty output. See `docs/logging.md`
for configuration, event fields, and privacy considerations.

## `migrate`

**Status: implemented (`t0026.2`).**

`projmgr.py migrate [--dry-run]` converts per-entry
`directories-private.org` files into `<registry>/projects.org`. The index's
existence marks the registry migrated.

```sh
projmgr.py migrate --dry-run
projmgr.py migrate
```

Migration validates every legacy file first, nests each accepted document
under its project heading without discarding prose or comments, writes the
complete index atomically, and only then removes the old files. It
conservatively rejects Org keyword lines whose scope cannot be preserved by
nesting. An empty set of legacy private files still produces an empty index
marker. `--dry-run` prints the proposed index and removal plan.

The command is resumable across interruption between the index write and old
file cleanup: it removes a leftover only when that file agrees with the
corresponding index section. Any conflict stops without overwriting either
version. Once the cutover lands, this is the only command allowed to read the
legacy files. See `docs/config.md` for the full validation and migration-gate
contract.

## `repair`

**Status: partially implemented (`t0032`, `t0051.2`, `t0052.1`).** Writing a
missing project-index section is the first automated fix. Structured findings
give every reported problem a recommendation, and one plan now feeds both the
report and the execution. Prompt and force details remain tracked by `t0052.2`
and `t0052.3`. The non-TTY gate checks for an executable planned action
(`t0043`).

`projmgr.py repair` diagnoses the registry — broken symlinks, task-file
discoverability, index consistency — and repairs what it safely can, asking
first.

```sh
projmgr.py repair                              # report, then ask before each fix
projmgr.py repair --force                      # repair without asking
projmgr.py repair --dry-run                    # report only; never asks, never writes
projmgr.py --registry ~/Projects repair
```

### What it reports

- A **note** is informational: a project with no task file, or a registry
  subdirectory that is not a project entry and is therefore ignored.
- A **problem** is something to fix: a broken or ambiguous project link, an
  unreadable task file, a file with no parseable task headings, duplicate task
  IDs, a missing or malformed registry index, or a registered project the index
  has no section for.

Notes alone never affect the exit status. Every problem must be followed by a
concrete suggestion. The suggestion may describe an automated repair that this
invocation can offer, name another command such as `pmgr migrate`, or identify
a specific path and manual action. Reporting a problem without a useful next
step is a command defect, not an acceptable fallback.

### Recommendations and repair plans

Diagnosis must produce a complete in-memory repair plan before any mutation.
Each finding records its problem text, recommended next step, and optional
automated action. Rendering and execution consume that same plan, so the
command cannot promise one change and perform another.

An action carries the change, not just its name: a one-line summary and the
paths it would write. Execution applies those values rather than working out
afresh what needs doing, which is what makes "only what was displayed" a
property of the code rather than a convention two functions happen to share.
An action whose kind has no executor is reported and never run, so describing a
new repair in the manager layer cannot start writing until the command layer
supplies the code to perform it.

For example, a missing `projects.org` section should say that `pmgr repair`
can add the section and show its proposed directories. An unmigrated registry
should recommend `pmgr migrate`. A broken link or ambiguous task file that has
no automated repair should still recommend a concrete command or filesystem
change; it must not imply that `--force` can solve it.

`--dry-run` prints the same findings, suggestions, and proposed automated
actions as the bare command, but never prompts or writes. After an interactive
decline or a failed repair, the unresolved finding and its recommendation must
remain visible in the final output.

### Asking first

A verb named `repair` should repair — it just must not do it behind your back.
The bare form therefore reports the plan, then prompts immediately before each
automated action, defaulting to No, and applies only actions individually
confirmed. Finding a problem is never itself permission to write. Canceling
stops the remaining plan without undoing already confirmed, atomic repairs.
This mirrors the subtraction prompt `set-dirs` already shows.

**`--force`** skips the prompts and applies every available fix. `--force` is
the suite's existing word for "skip the safety" (`add --force` repoints links in
an existing entry; `rm --force` removes a whole entry), so `repair` uses the same
word rather than inventing `--fix`.

**`--dry-run`** reports and stops. It never prompts and never writes, which
makes it the safe scripting interface for diagnosis.

### Writing a missing index section

A project registered before `add` wrote index sections has none, and `repair`
offers it the same section `add` would have written, `Directories` included.
The directories the section would start with are listed with the finding, so
the answer to the prompt can be an informed one. This is how a registry filled
in before `t0051` catches up without re-registering every project. `repair`
re-diagnoses after its fixes rather than deducing what is left — a repair can
reveal or resolve more than the action that ran — so it exits 0 when the ones
it applied were all that was wrong, and otherwise reprints what remains.

**When it has a fix to offer and cannot ask** — no TTY, no `--force` — `repair`
refuses and exits 1 rather than hanging on a prompt nobody can answer or
silently deciding to write. A non-interactive caller must then say which it
wants: `--dry-run` or `--force`.

The refusal is conditional on there being an automated action to confirm, and
that condition is the whole point of it. A run whose problems have only manual
recommendations has nothing to prompt about, so it reports and exits on the
normal rule — never 1. Today `pmgr repair` can add missing index sections; other
findings are diagnostic only. Reporting is not an interactive act, and a
command that only reports stays usable from a script (`t0043`). Actions without
a registered executor also remain diagnostic and do not require a TTY.

For the same reason `--force` says so when it had nothing to apply, rather than
exiting silently on a non-zero code.

### Exit status

One rule, shared with `ortask.py repair`:

| Condition | Exit |
|---|---|
| No problems found | 0 |
| Problems remain when the command finishes | 2 |
| The registry itself could not be read | 1 |
| A fix needed confirming and none could be asked for | 1 |

Exit 1 covers both "I could not read the subject" and "I would not act without
asking", which a caller cannot tell apart. That is tolerable only because the
second is reachable only when a fix exists and was declined the chance to run;
if callers turn out to need the distinction, split it rather than overloading
further.

"Remain" is what makes `--force` honest: a run that fixes everything exits 0, and
one that fixes four of five problems exits 2, because something is still wrong.
`--dry-run` fixes nothing, so any problem leaves it at 2.

### Index and migration state

With the registry index in place (`t0026`), `repair` also diagnoses migration
and index state. A missing index is a `run pmgr migrate` problem; so are an
unreadable or malformed index, stale or duplicate project sections, duplicate
direct-child `Directories` sections, and any legacy private file left beside an
index. Centralized config can outlive the entry it configures, which per-entry
files could not do; `repair` is what makes that visible. It remains usable
before migration and exits 2 rather than refusing to run.

## `report`

**Status: implemented (`t0058`).** Design and decisions: `docs/report.md`.

`projmgr.py report` is a static version of the `pmgr -i` navigator. It prints
a table of every registered project, then the high-priority work grouped by
project, then a section of open tasks for each project that has any. Projects
come in registry order: project priority, then name.

```sh
projmgr.py report
projmgr.py report --no-pager
projmgr.py report --layout standard
projmgr.py report --layout brief
```

The brief layout shows the open workload, up to five high-priority task
rows, and any task-source issues. Run `pmgr help report` for commands
to drill down.

```text
Project report                                              Registry: ~/Projects
2026-11-22 14:20 PST · open only · priority order

Projects
  [A] newsletter      2 open        3d    Monthly newsletter
  [B] notes           (no task file)  -
  [ ] website         5 open        2w

High priority
[A] newsletter
  TODO    t0002 [#B] Pick a theme for December                                :2
  TODO    t0003.1 [#A] Send the draft to reviewers                            :5
[ ] website  ·  2 [#A] tasks, listed below

[A] newsletter  ·  ~/src/newsletter  ·  tasks.org  ·  2 open  ·  3d
  Monthly newsletter
  TODO    t0002 [#B] Pick a theme for December                                :2
  DONE    t0003 Write the November issue                                      :4
  TODO      t0003.1 [#A] Send the draft to reviewers                          :5
  TODO    l9 Renew the mailing-list domain :admin: [blocked]                  :9

[ ] website  ·  ~/src/website  ·  tasks.org  ·  5 open  ·  2w
  ...
```

- **Projects** uses the navigator's rows, so problems such as a broken link or
  a missing task file show here, and such projects get no section.
- **High priority** is weighted by project priority: an `[A]` project lists
  its open `[#A]` and `[#B]` tasks, a `[B]` or `[C]` project its `[#A]` tasks,
  and an unprioritized project gets only a count of its `[#A]` tasks. Only
  explicit priority cookies count.
- **Project sections** start with the navigator's summary line (directory and
  task file), workload, and age, then the description and the open tasks in
  source order, indented by depth.
- Open means `TODO`. A closed heading is shown, with its state, only when it
  has open subtasks.
- A task with no ID, or with a clashing one, is shown by its `lLINE` selector.
  Dependency markers (`[blocked]`, `[?]`) are the task list's.
- Each row ends with the heading's 1-based `:line` in the section's task file.
- On a terminal, output goes through `$PAGER`, falling back to `less -FRX`, and
  is printed directly if neither starts. `--no-pager` skips the pager; output
  that is not going to a terminal is never paged.
- `--layout` picks a named layout. `standard` is the only one so far.
- `report` writes nothing, including the activity log. It exits 0 when the
  registry can be read, even if some projects have problems, and 1 otherwise.

There is no `--json` form yet; machine-friendly report output is `t0059`. For
data, use `list --json` and `ortask.py --file FILE list --json`.

## `rm`

`projmgr.py rm NAME` removes one project's registry entry. The real project
directory and its Org file are never touched.

```sh
projmgr.py rm newsletter
projmgr.py rm newsletter --dry-run
projmgr.py rm newsletter --force
```

Everything a registry entry normally holds is a symlink, so removing it destroys
nothing. Anything else in the entry is real data that exists nowhere else:

- A regular file — a private directory list, say — makes `rm` stop and name it.
  `--force` deletes it along with the entry.
- A real subdirectory makes `rm` stop and refuse outright. Remove it by hand;
  this command does not delete trees.

Removing the entry directory by hand is equally valid.

## `set`

**Status: implemented (priority only).**

`projmgr.py set [--project PROJECT] --priority A|B|C|none` changes fields of one
registered project in `projects.org`.

```sh
projmgr.py set --project atlas --priority B
projmgr.py set --priority none          # infer current project; remove the cookie
projmgr.py set --project atlas --priority A --dry-run
```

`--project` is chosen as in `set-dirs`. Each field is a named option, and the
fields given in one call are written together: one atomic write, one activity
log event (`set`), one commit. Giving no field is an error. Only the project's
heading line changes; `none` removes its `[#X]` cookie. `--dry-run` prints the
changed heading. Committing follows `add`: `--commit`, `--no-commit`, or a
prompt at a terminal; the message is `Set project 'NAME' priority to X (pmgr
set)`, and only `projects.org` is committed.

How it may grow (proposal, Claude, 2026-12-06; not implemented):
`--description TEXT` for the `:DESCRIPTION:` property; `--property KEY=VALUE`,
repeatable, for other properties; and `--dirs`, which would absorb `set-dirs`
(kept as a deprecated alias, as `projadd` is for `add`). A rename would need
its own design, since it touches the registry entry's symlinks.

## `set-dirs`

**Status: implemented (`t0031.1`).**

`projmgr.py set-dirs [--project PROJECT] DIRECTORY...` writes a directory stack
into the project's private list — the other direction from `cdproj`, which
reads one.

```sh
projmgr.py set-dirs --project atlas ~/src/atlas ~/src/atlas/docs
projmgr.py set-dirs ~/src/atlas ~/src/atlas/docs  # infer current project
dirs -l -p | projmgr.py set-dirs --stdin --missing remove
```

Omitting `--project` selects the project containing `$PWD`, by walking up for a
project root and matching it against the registry; no match, or more than one,
is an error rather than a guess. Directories arrive as arguments, or on stdin
with `--stdin`. The two inputs are mutually exclusive, and zero directories is
an error in either form. Paths under `$HOME` are stored with `~`.

Directories the live list adds are written without asking. Directories it drops
are not assumed to be unwanted, so `set-dirs` prompts to remove them, keep them,
or cancel; `--missing keep|remove` answers that without a prompt, which is what
`--stdin` needs, since it has taken stdin. A fully migrated index is required;
`set-dirs` never creates one or reads a legacy private file. Only the project's
own direct-child `Directories` subtree is rewritten. `docs/cdproj.md` has the
full specification, including the `cdproj -s` shell wrapper that supplies the
live stack.

## Telling the two lists apart

`ptui` and `cdproj` are built from one project list, one row builder, and one
highlight anchor, because a project is a project either way. That made them
look alike enough to be confusing, so each surface names itself and says
something different in its third column:

|                | `ptui`              | `cdproj`           |
|----------------|---------------------|--------------------|
| Title          | `Project navigator` | `Change directory` |
| Row label      | `PROJ`              | `CD`               |
| Row detail     | priority, open-task count, description | effective directory count and project location |

```text
Project navigator                                  Registry: ~/Projects
~/src/atlas  ·  tasks.org

▶  1  PROJ    [A] atlas         3 open  Release automation
   2  PROJ    [ ] newsletter    1 open  Weekly publication
```

```text
Change directory                                   Registry: ~/Projects
~/src/atlas  ·  tasks.org

▶  1  CD      atlas          3 dir*  ~/src/atlas
   2  CD      newsletter     2 dir   ~/work/newsletter

* = custom · ↑↓/jk · ↵ select · e edit · Esc/q cancel
```

The count is the number of open top-level tasks, the same rows `list` prints,
so the two never disagree. In `cdproj`, the count is the effective stack size
after path resolution, deduplication, and project-root fallback. A trailing `*`
means the registry-defined custom stack wins; an unmarked count comes from the
project Org file or the project root. The UI says “custom” rather than exposing
the registry implementation term “private.”

Both labels stay in `menu.PROJECT_ROW_LABELS`, which is what colors a row as a
project rather than a task. Renaming one without adding it there would quietly
turn its rows gray.

The second line is shared: whichever project is highlighted, both menus name
its directory and its task file there, and the registry sits right-aligned on
the title line. See "Do not obscure the location of stuff" in
`docs/interactive.md`. `cdproj` shows the directory in its rows as well, which
is a little redundant — but the task file is not redundant there, since it is
one of the two files that can define a `* Directories` section.

In the numbered dashboards there is no highlight to describe, so the navigator
puts the location back in its rows, with the count in parentheses:

```text
┃ # ┃ Project     ┃ Location                               ┃
│ 1 │ atlas       │ ~/src/atlas  (3 open)                  │
```

## Shell completion

`misc/ortask-completion.bash` registers completion for `projmgr.py`,
`./projmgr.py`, `pmgr`, `ptui`, and the `cdproj` shell function. Subcommands and
options complete from static lists (`report --layout` completes its layout names); the arguments that name a project —
`cdproj PROJECT`, `rm NAME`, `set-dirs --project PROJECT`, and the shell's
`cdproj -s PROJECT` — complete from `list --format names`, so a TAB sees
exactly the projects the registry holds.

`cdproj` needs its own completion function rather than sharing `pmgr`'s. The
shell function supplies `cdproj --out FILE` itself on loads and `set-dirs` on
saves, so there is no user-entered subcommand in the words for
`_projmgr_complete` to find.

Completion runs `projmgr.py` (or `$ORTASK_PROJMGR`, the same variable
`misc/cdproj.func.sh` uses) once per TAB, about 150ms. Failures are silent: a
missing registry or an unreadable one yields no completions rather than an error
in the middle of the prompt.

## Compatibility aliases

- `projadd` still dispatches to `add`; new documentation should use `add`.

`doctor` is obsolete rather than deprecated: it is no longer parsed or
completed. Use `repair --dry-run` for its former read-only behavior.

## Not planned

`scan` is **not** planned. It was specified once in a since-deleted
`docs/scan.md`, then folded into `projmgr.py list`; `docs/projects.md` records
why registry membership stays explicit rather than discovered. Registration
friction is answered by `add` instead.

## Safety

`list`, `log`, `info`, and `repair --dry-run` are read-only. `repair` without
`--dry-run` may write, but only after confirming each fix, and it refuses to
run unattended without `--force`. `add` creates directories and symlinks inside
the registry and writes its project's index section; `repair` writes that
section for a project registered before `add` did. `rm` removes only a registry
entry, and only its symlinks unless `--force` is given. `init` writes only
`ortask.ini`. `migrate` atomically writes `projects.org` before removing
validated legacy files. `set-dirs` edits only one bounded section in that
index. `cdproj` writes the file named by `--out`, and can open or initialize a
project's section in an already-migrated index when asked to edit it; it never
writes Org task content. `docs/projects.md` states the general rule these
follow: the registry, `ortask.ini`, and files named by an explicit `--out` are
the only things the project layer writes.
