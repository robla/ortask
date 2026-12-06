# Consolidated TODO report (t0058)

Goal (RobLa): replace TODO.sh with a useful summary of TODO lists scattered
across projects and other sources. ortask should handle only Emacs Org files
and serve as one component of that broader system.

`t0058` delivers `pmgr report`: a read-only, human-readable report of every
open task in every registered project. It closes when `pmgr report` ships.
Machine-friendly report output is a separate task, `t0059`.

## Decisions

These answers were collected in this document's former "Open questions"
section (2026-11-07 to 2026-11-22).

- **Interface (RobLa):** the interface to the wider desktop ecosystem is a
  `--json` switch, at least at first. A library with stable interfaces may
  come later.
- **Scope (RobLa, question 1):** "aggregate elsewhere. This report will only
  be a report from stuff ortask.py manages." Combining ortask with other
  sources is not part of this repository.
- **Enumeration (RobLa, question 2):** finding the Org files is `pmgr`'s job.
  `pmgr list --json` does this (see below).
- **Subtask depth in `pmgr list --json` (RobLa, question 3):** "Pick something
  reasonably simple until I explicitly ask for it." Working default (Codex):
  top-level tasks only, with `subtasks: []`.
- **Unnumbered headings (RobLa, question 4):** t0058 waits on t0008. t0008
  shipped in `f65e6f5` and was marked DONE on 2026-11-22.
- **Content (RobLa, question 5):** don't aim for parity with TODO.sh.
  "Proceed as if I'm going to stop doing task tracking anywhere else
  immediately." The report covers all open work.
- **Location (RobLa, question 6):** "As `pmgr report`."
- **Shape (RobLa, question 7):** a high-priority section at the top, subsorted
  by project, then one section per project. Expect several report layouts
  while RobLa tries out different ways of showing the data. No `--json` yet,
  but machine-friendly output is a near-term requirement (`t0059`). It should
  be "easy for tools to consume and for users to review."
- **Weekly IDs are not special (RobLa, 2026-11-22):** `tw` IDs, like the other
  timestamp forms, are only a vaguely readable way to make unique-ish
  identifiers that look less random than git commit IDs. The report gives them
  no special treatment, and has no "this week" section.

## JSON producers (implemented)

Codex implemented these in `749392a` and `3441ffd`.

- `ort list --json` (alias of `--format json`) always prints a JSON array when
  the file is readable: `[]` for no tasks or no matches, exit 0. Each record
  has `id` (`null` for a heading without one), `state`, `priority`, `title`,
  `tags`, `level`, `line` (1-based), and `subtasks` (always a list). See
  [`ort list`](ortask.md#list).
- `pmgr list --json` has one record per registered project: `project`,
  `path`, `file`, `priority`, `description`, `status`, `warning`, and
  top-level `tasks` in the same record shape. See the
  [project report contract](projmgr.md#json-report).
- `--json` is also accepted on `ort info`, `ort log`, `pmgr info`, and
  `pmgr log`.

External tools that combine ortask with other sources read these two commands.

## `pmgr report`

Status: implemented. Command reference: [`report`](projmgr.md#report).

```sh
pmgr report               # page the report on a terminal
pmgr report --no-pager    # print it straight to stdout
pmgr report --layout standard
pmgr report --layout brief
pmgr help report           # commands for exploring the report
```

`report` is read-only. It writes nothing, not even the activity log. The
global `--registry` option applies as it does to `list`.

### Contents

The `standard` layout is a static version of the `pmgr -i` navigator, not a
copy of it (RobLa, 2026-11-22: "a hybrid of your proposal and the current
'standard' layout (actually, mostly your version)"). It has four parts:

1. **Header:** "Project report" with the registry on the right, as on the
   navigator's title line. Under it, the generation time and a view badge
   (`open only · priority order`), like the view-options "Showing:" line.
2. **Projects:** one navigator row per registered project (priority,
   name, open top-level tasks, age of the task file, description), from the
   same `projectview.navigator_row()` that `pmgr -i` uses. Problems such as a
   broken link or a missing task file appear here and nowhere else.
3. **High priority:** grouped by project, each group headed by the project's
   priority and name (`[A] household`). Project priority counts as much as
   task priority, because a high-priority task in a high-priority project,
   or even a medium-priority one, outranks a high-priority task in a `[C]`
   or unprioritized project (RobLa, 2026-11-22). So:
   - an `[A]` project lists its open `[#A]` and `[#B]` tasks;
   - a `[B]` or `[C]` project lists its open `[#A]` tasks;
   - an unprioritized project gets one summary line counting its open `[#A]`
     tasks, which are listed in its own section ("we only get a summary of
     the high priority tasks in the unprioritized projects", RobLa).
4. **One section per project with open tasks**, in the same order. The
   heading is the navigator's summary line for that project
   (`projectview.project_summary()`: directory and task file) with its
   priority, workload, and age. The description follows, then the task rows.

Projects come in registry order: project priority, then name
(`manager.project_priority_sort_key`), as in the navigator's default sort.
Tasks keep their source order.

Task rows follow the task list: a state column, indentation for depth, then
the ID (or `lLINE` when a task has none or its ID clashes), the priority
cookie, title, tags, and the dependency marker (`[blocked]`, `[?]`). Each row
ends with its 1-based `:line` in the task file named in the section heading.
Row numbers, the cursor, and ▸/▾ markers are left out: they exist for
navigating, and the report is fully expanded.

Working defaults (Claude), not decided by RobLa:

- "Open" means `TODO`. `DONE`, `MOOT`, and the deprecated `SUPERSEDED` are
  closed.
- Only explicit priority cookies count. Org reads an unmarked heading as
  `B`, which would put every task of an `[A]` project in the high-priority
  section.
- A project priority other than `A`, `B`, or `C` is treated like `C`.
- A task listed under high priority also appears in its project's section, so
  each section is the complete open list for that project.
- A closed task whose subtasks are still open is shown with its state, so the
  open subtasks stay attached to their parent. A subtask under high priority
  is shown on its own, without its parent.
- Rows show `:line` rather than a full `path:line`, which makes them easier to
  scan but not clickable. The path is in the section heading.
- Rows pad to 80 columns to align `:line`. Longer rows are not cut; the pager
  wraps them.
- The exit status is 0 whenever the registry itself can be read, even if
  some projects have problems. An unreadable registry exits 1.

### Output and layouts

Working defaults (Claude):

- When stdout is a terminal, output goes through `$PAGER`, falling back to
  `less -FRX`. If neither can be started, it is printed directly.
  `--no-pager` skips the pager. Output that is not going to a terminal is
  never paged.
- Plain text, no color, in the first version.
- Because RobLa expects to try several layouts, the report is built in two
  steps: a report model (projects with their navigator inputs, open-task
  trees, and high-priority groups), then a renderer. Renderers
  are named, and `--layout NAME` picks one. The first version ships one
  layout, `standard`, which is also the default. The `brief` layout shows
  the registered project and open task totals (including open subtasks),
  up to five individual high-priority tasks, a count of any remaining
  qualifying tasks, the unprioritized project summary, and task-source
  issues when present. `t0059` tracks machine-friendly output.

### Code layout

Working default (Claude), following `~/docs/llmguidelines/docs/py-subcommand-pattern.md`:

- `projmgr_cmds/report.py`: `register(subparsers)` and `run_report(args)`,
  the first `projmgr` subcommand in its own module. The other verbs stay
  where they are, since migrating them is not part of this task.
- `ortasklib/report.py`: builds the report model and renders the layouts.
  Like all of `ortasklib`, it parses no arguments and never calls
  `sys.exit`. It reuses the project discovery and `status` logic behind
  `pmgr list --json`, and the task record behind `ort list --json`, in the
  same process, with no subprocesses. New reads go through
  `orglib.parse(text).tasks()` (see `t0020`).
- `ortasklib/projectview.py`: the navigator's project row, summary line, and
  workload and age columns, moved out of `projmgr.py` so `pmgr -i` and
  `pmgr report` draw projects with the same code. `projmgr.py` keeps its old
  underscore names as aliases.
- `report` is registered in alphabetical order in `projmgr.py`, its help, the
  shell completion (`misc/`), and `docs/projmgr.md`. `CLAUDE.md`, `AGENTS.md`,
  and `GEMINI.md` list the new verb.

### Tests

Fixture registries, following `docs/testing.md`:

- The high-priority section weighs project priority: `[#A]` and `[#B]` from
  an `[A]` project, `[#A]` from a `[C]` one, and only a count from an
  unprioritized one, in registry order.
- The exact `standard` layout, with a dependency marker.
- Nested open subtasks, an open subtask under a closed parent, a task without
  an ID, and clashing IDs.
- A project with no open tasks, and problem statuses shown only in the
  project table.
- An empty registry.
- The report never writes to disk.
- The pager is skipped when stdout is not a terminal and with `--no-pager`.

## Machine-friendly output (t0059)

RobLa's requirements: easy for tools to consume and for users to review. These
are proposals. The decision belongs to `t0059`. Other models may add
attributed proposals here.

- **Org (Proposal, Gemini):** `TODO` keywords, `[#A]` cookies, and
  `[[file:path::line]]` links. Easy to review in Emacs or `less`, but a
  downstream script needs an Org parser.
- **YAML, stdlib-emitted subset (Proposal, Gemini):** Clean to scan in a
  pager, and readable by `yq` and Python. Writing it needs no dependency if
  the emitted subset is kept small, but reading it in Python needs PyYAML,
  which is not in the standard library.
- **Structured JSON (Proposal, Gemini):** one report object (`generated_at`,
  `high_priority`, `projects`). The easiest for `jq` and scripts, but dense to
  read unless pretty-printed or filtered.
- **JSON Lines (Proposal, Claude):** one record per task, with `project` and
  `file` on each line, like `ort log`. Easy to `grep` and stream, but
  structure that is shared, such as project metadata, repeats or needs its
  own record type.
- **Line-oriented JSON (Recommendation, Claude):** one valid JSON document,
  indented down to the project level, with each task record on a single line.
  Any JSON tool can read it, and in a pager it reads almost like the text
  report, one task per line. It reuses the task records `--json` already
  defines, so there is no new schema for tasks, only the report envelope.

## Background

### What TODO.sh did (observed, Claude, 2026-11-07)

`~/bin/TODO.sh` is a 16-line `sh` script (symlinked into `nowtools`). It reads
no Org files. It prints the section of `${ZIMDIR}/TODO.txt` between
`====== TODO ======` and `* ENDHIGHPRIORITY`, a `file://` link back to that
page, and the current ISO week (`date +'%gW%V'`), all through `less -F`.
The replacement in `nowtools` calls `projmgr.py report --layout brief
--no-pager` and `projmgr.py help report`, then displays both together.
It forwards an optional `--registry DIR` to both commands.

### Original gap audit (Gemini, 2026-11-07)

Before the JSON producers above, Gemini found that `--format json` had no
`--json` shorthand. `ort list` printed nothing on stdout when no task
matched, and its records dropped `priority`, `tags`, and `line`.
`pmgr list` emitted only `id`, `state`, and `title`, and folded every problem
into a free-text `warning`. Claude added that a file with no task headings
also exited 1 with empty stdout. All of these were fixed in `749392a` and
`3441ffd`. Dependency status in JSON was left out on purpose and belongs to
`t0056`.
