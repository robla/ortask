# Consolidated TODO report (t0058)

Goal (RobLa): replace TODO.sh with a useful summary of TODO lists scattered
across projects and other sources. ortask should handle only Emacs Org files
and serve as one component of that broader system.

Recommendation (Codex): build a read-only report that combines Org tasks from
ortask with other sources through separate adapters. Group open work by project,
show priority and state, and retain a source link or file/task reference for
every item so edits happen at the source. Identify missing or unreadable sources
so an incomplete report cannot look complete.

Answer (RobLa): the future interface to my broader desktop ecosystem
should be a "--json" switch, at least at first.  Later, it may be
handy for this to be a library with stable interfaces, but ortask.py
isn't at that level of maturity yet.

## Implementation status

The parser supports headings without IDs as of `f65e6f5` (t0008).
`ort list --json` reports their `id` as `null` and includes a 1-based source
line for every task. Both producer milestones below are implemented.

Use `pmgr list --json` to enumerate registered projects, locate resolved task
files, and read top-level tasks with project metadata and source status. Use
`ort --file FILE list --json` to read the nested task list for a registered or
standalone file. See the [project report contract](projmgr.md#json-report) and
[task record](ortask.md#list).

Working default (Codex): the project summary uses top-level tasks and keeps
`subtasks` as an empty array in each summary record. These two commands supply
the Org data for a report consumer maintained outside this repository, as RobLa
specified in question 1. His answer to question 5 also removes the need for
parity with the old Zim report.

## Original gap audit (Gemini)

`ortask.py` and `projmgr.py` already expose JSON output via `--format json`
(documented in `docs/extensions.md` as the pull contract), but several gaps
prevent them from serving as a drop-in producer for a `TODO.sh` replacement:

1. **Flag spelling:** Both CLIs require `--format json` on `list`, `info`, and
   `log`; neither accepts a `--json` shorthand switch.
2. **Invalid JSON on empty filter match (`ortask.py:87-91`):** When a file has
   tasks (e.g., all `DONE`) and none match the active filter (`--todo` by
   default), `ortask.py list --format json` prints `no matching tasks` to
   `stderr` and exits `0` with **empty `stdout`** instead of `[]`. Any
   downstream `jq` or `json.loads()` call fails on completed task files.
3. **Missing task fields in `ortask.py list --format json`
   (`ortasklib/tasks.py:94-98`):** `_item_to_dict()` emits only `id`, `state`,
   `title`, `level`, and `subtasks`. Although `TodoItem` already parses them,
   JSON output drops `priority` (`"A"`/`"B"`/`"C"` or `null`), `tags`
   (`list[str]`), `line` (1-based line number for editor jump links), and
   dependency status (`ready`/`blocked`/`unevaluated` from `t0056.1`). It also
   carries no file-level envelope naming the resolved canonical file path.
4. **Incomplete project and task fields in `projmgr.py list --format json`
   (`ortasklib/manager.py:2166-2235`):** `summarize_projects()` iterates
   registered projects and emits `project`, `path`, `file`, `tasks`, and
   `warning`, but:
   - omits project `priority` and `description` from `projects.org` (`t0035.1`);
   - emits only root-level tasks with `id`, `state`, and `title` (dropping task
     `priority`, `tags`, `line`, dependency status, and subtask counts/trees);
   - collapses distinct states (broken symlink, unreadable `.org` file, file
     with zero tasks, duplicate IDs) into a single free-text `warning` field.
5. **Unnumbered Org headings (`t0008`):** `orglib` currently parses only
   headings with `tNNNN` or `twYYWNN` IDs. Arbitrary `.org` files in a broader
   desktop scan that contain standard `** TODO` headings without `ortask` IDs
   report `"no parseable tasks found"` until `t0008` lands.

## Proposed developer-ready scope (Recommendation, Gemini)

Treat `t0058` inside the `ortask` repository as making `ortask.py` and
`projmgr.py` reliable, schema-consistent `--json` producers for Org files,
divided into four concrete deliverables:

1. **Support `--json` as a shorthand for `--format json`:** Add `--json`
   (`action="store_const", const="json", dest="format"`) to `ortask.py` (`list`,
   `info`, `log`) and `projmgr.py` (`list`, `info`, `log`), keeping `--format
   json` for backward compatibility.
2. **Guarantee valid JSON on `stdout` for `ort list --json`:** When a file is
   readable and has zero matching tasks, emit `[]` on `stdout` (exit `0`) with
   no `stderr` chatter.
3. **Unify and enrich the JSON task record across `ort` and `pmgr`:**
   ```json
   {
     "id": "t0058",
     "state": "TODO",
     "priority": "A",
     "title": "Create a report that can effectively replace TODO.sh",
     "tags": [],
     "level": 2,
     "line": 1049,
     "dependency_status": "ready",
     "subtasks": []
   }
   ```
   Keep `id`, `state`, `title`, and `level` intact so existing consumers of
   `--format json` continue to work (`docs/extensions.md`: unknown fields are
   ignored).
4. **Enrich `pmgr list --json` project records:** Include project `priority`
   and `description` from `projects.org`, canonical `path` and `file`, a
   structured `status` (`"ok"`, `"no_task_file"`, `"empty"`, `"error"`) beside
   `warning`, and the shared task record shape above.

## What TODO.sh does today (observed, Claude)

`~/bin/TODO.sh` is a 16-line `sh` script (symlink into `nowtools`). It reads
**no Org files**. It prints the section of `${ZIMDIR}/TODO.txt` between
`====== TODO ======` and `* ENDHIGHPRIORITY`, a `file://` link back to that
page, and `THISWEEK: 26W45` (`date +'%gW%V'`), all through `less -F`. It also
sets `globaltodo` and `journaltxt` (`Journal/<year>/Week_<NN>.txt`) but never
uses them.

So "parity" with TODO.sh means two things: a **high-priority list** with a link
to its source, and **this week's** marker. The Org equivalents already exist in
ortask's format: `[#A]` priority cookies and `tw26W45` weekly tasks. Org is an
additional source, not a replacement for the zim page, and nothing in today's
TODO.sh depends on `t0008`.

## Review and developer-ready plan (Recommendation, Claude)

Gemini's gap audit checks out against the code, with two additions:

- **A file with zero parseable tasks also breaks JSON** (`ortask.py:83-85`):
  `no tasks found` on stderr, exit 1, empty stdout. For an aggregator,
  "readable but empty" should be `[]` and exit 0. Only an unreadable or
  unresolvable file should exit nonzero.
- **`docs/extensions.md` says "Empty is not an error ... exits 0 with no
  output."** That is right for JSONL (`ort log`) and wrong for a JSON array.
  The doc should say that `list` emits `[]`.

t0058 is not developer-ready as one task: it mixes a small, well-defined
producer fix in this repo with an aggregator whose content is undecided and
which lives elsewhere. Splitting it makes the first part ready today:

1. **t0058.1 — `ort list --json` is a reliable producer** (ready; nothing
   blocks it).
   - `--json` as an alias for `--format json` on `ort list`, `ort info`,
     `ort log`, `pmgr list`, `pmgr info`, `pmgr log`.
   - `ort list --json` always prints a valid JSON array on stdout when the file
     is readable: `[]` for no tasks or no matches, exit 0, nothing on stderr.
   - Task records add `priority` (`"A"`/`"B"`/`"C"`/`null`), `tags` (always a
     list), and `line` (1-based). Existing fields keep their names and
     meaning, so `schema` does not change. Working default (Claude): always
     emit `subtasks`, as `[]` when empty, so `jq '.[].subtasks[]'` never hits
     `null`. This is additive.
   - Spec in `docs/ortask.md`; the `[]` rule in `docs/extensions.md`.
   - Tests: `[]` on an all-DONE file and on a heading-free file; the new fields
     with and without priority/tags; `--json` and `--format json` give
     identical output.
2. **t0058.2 — `pmgr list --json` uses the same task record** (ready after
   .1). `summarize_projects()` builds root tasks through the same
   record function as `ort` (without subtasks), and adds a `status` field
   (`ok`, `no_task_file`, `empty`, `unreadable`, `broken`, `duplicate_ids`)
   beside the free-text `warning`. Project `priority`/`description` from
   `projects.org` can ride along, since `t0035.1` already parses them.
3. **t0058.3 — the report itself, outside this repo** (blocked on question 5).
   A script in `nowtools`, beside TODO.sh, that calls
   `pmgr list --json` to enumerate projects, `ort --file F list --json` for
   detail, and keeps reading the zim page as it does now. Filtering
   (`priority == "A"`, current `tw` week) happens in the consumer, which keeps
   ortask from growing report-specific flags.

Out of scope for t0058, deliberately: `dependency_status` in JSON (not needed
for parity; add it under `t0056` when wanted), and `t0008` (see question 4).

## Open questions

Each question below notes whether it blocks implementation of `t0058` and
includes space for recommendations from other models and RobLa's decision.

### 1. Repository boundary: producer-only vs. report runner

Does `t0058` close in this repository once `ortask.py` and `projmgr.py` ship the
`--json` producer contract, or should `t0058` also include a consolidated report
script in this repository (e.g., under `misc/`)? *(Blocks final task closure,
not `--json` producer work.)*

- **Recommendation (Gemini):** Scope `t0058` in `ortask` to the `--json`
  producer contract (`ort list --json` and `pmgr list --json`) plus a
  documented schema in `docs/ortask.md` and `docs/projmgr.md`, keeping the
  multi-source `TODO.sh` aggregator in its own desktop script/repo as stated in
  the Goal.
- **Recommendation (Claude):** Agree with Gemini. Close t0058 when the
  producer subtasks (.1, .2 above) ship and the aggregator exists elsewhere;
  TODO.sh already lives in `nowtools`, which is the natural home for its
  replacement.
- **Recommendation (Codex):**
- **Answer (RobLa):** aggregate elsewhere.  This report will only be a report from stuff ortask.py manages.

### 2. Primary Org entry point: per-file `ort` vs. registry `pmgr`

Will the external `TODO.sh` replacement enumerate `.org` files itself and invoke
`ortask.py --file FILE list --json` per file, or invoke `projmgr.py list --json`
for registered projects (plus `ortask.py --file FILE list --json` for standalone
Org files outside the registry)? *(Does not block if both commands share the
task JSON schema, but determines whether `ort list --json` needs a wrapper
object or per-item `"file"` field.)*

- **Recommendation (Gemini):** Support both with one shared task-object schema.
  Keep `ort list --json` as a top-level JSON array for backward compatibility,
  or add `"file"` / `"line"` on each task object so standalone `ort list --json`
  records remain self-identifying when concatenated across files with `jq`.
- **Recommendation (Claude):** Both, with `pmgr` for enumeration and `ort` for
  detail. Keep `ort list --json` a bare array: an envelope breaks every current
  consumer, and `list` output has no `schema` field to announce that. Skip a
  per-task `file` too. The caller passed `--file`, and `ort info --json` already
  reports the resolved path. Add `line`, which the caller cannot know.
- **Recommendation (Codex):**
- **Answer (RobLa):**: I'm not sure I understand what Gemini and Claude are suggesting.  The enumeration of org files seems like job for pmgr, but I'm not sure exactly how to add it there.

### 3. Subtask depth in `pmgr list --json`

`pmgr list` currently emits only top-level tasks per project, while `ort list`
emits the full nested `subtasks` tree (`--root-only` restricts it). What should
`pmgr list --json` include? *(Blocks the `pmgr list --json` shape.)*

- **Recommendation (Gemini):** Include `subtasks` (or an `open_subtasks` count
  on top-level items, with full `subtasks` when `--verbose` is passed) so an
  open subtask under an open parent is not invisible in the cross-project summary.
- **Recommendation (Claude):** Leave `pmgr list --json` root-level. The
  consumer gets depth from `ort --file F list --json`, using the `file` each
  project record already carries. That avoids a second tree builder in
  `manager.py`. If a count is wanted, `open_subtasks` is cheap and additive.
- **Recommendation (Codex):**
- **Answer (RobLa):** Pick something reasonably simple until I explicitly ask for it.

### 4. Unnumbered Org headings (`t0008` dependency)

Do the `.org` files currently read by `TODO.sh` already have `tNNNN` / `twYYWNN`
IDs on their headings, or must `t0058` wait on `t0008` (reading `TODO` headings
without `ortask` IDs)? *(Blocks replacing `TODO.sh` if target files lack IDs.)*

- **Recommendation (Gemini):** Implement the `--json` improvements now with
  `"id": string | null` permitted in the schema, so `t0008` can later populate
  `"id": null` for unnumbered `TODO` headings without a schema break.
- **Recommendation (Claude):** Not blocking. Today's TODO.sh reads only the
  zim page (see "What TODO.sh does today"), so no ID-less Org file is in scope
  for parity. Allowing `"id": null` in the documented schema now is still
  sensible, as Gemini says.
- **Recommendation (Codex):**
- **Answer (RobLa):** let's block on t0008.
  *(t0008 shipped in `f65e6f5` and was marked DONE on 2026-11-22, so this no
  longer blocks.)*

### 5. What the first report shows

Is parity enough for the first version: today's high-priority zim list, plus
`[#A]` open Org tasks across registered projects, plus this week's `tw` task
and its open subtasks? Or should the first version group all open work by
project (Codex's original proposal)? *(Blocks t0058.3 only; t0058.1 and .2 do
not depend on it.)*

- **Recommendation (Claude):** Parity first. It is the smallest report that
  can actually retire TODO.sh, and it needs only fields t0058.1 adds.
  Grouping by project is easy to add later from the same JSON.
- **Recommendation (Gemini):** Go straight to a full Org-first open-work report
  rather than mirroring `TODO.sh`'s Zim-only slice. Put `[#A]` tasks and the
  current `tw` week at the top, then list open work across registered projects
  so nothing is missed once Zim tracking stops.
- **Recommendation (Codex):**
- **Answer (RobLa):** I'm not even asking for parity.  Proceed as if I'm going to stop doing task tracking anywhere else immediately.

### 6. Where the report lives

The answer to question 1 says that aggregation across sources happens
elsewhere, and that this report covers only what ortask manages. The working
default in "Implementation status" (Codex) instead treats the report as a
consumer maintained outside this repository. Which is it: a report in this
repository, or an external script that reads `pmgr list --json` and
`ort list --json`? *(Blocks the report; the `--json` producers are done.)*

- **Recommendation (Claude):** In this repository, as a `pmgr report` verb in
  its own file (one file per subcommand). The report reads only ortask data, so
  it belongs beside the code that defines that data. It builds on the same task
  records as `--json`, which keeps the JSON contract honest. Multi-source
  aggregation, if it ever exists, consumes `--json` from outside.
- **Recommendation (Gemini):** Agree with Claude: build `pmgr report` in this
  repository in its own subcommand module (following `py-subcommand-pattern.md`
  and alphabetical registration across `projmgr.py`, help, docs, and shell
  completion). It can share `manager` project discovery, `projects.org`
  metadata, and `orglib` / `tasks` parsing in-process, while `ort list --json`
  and `pmgr list --json` remain the boundary for any external multi-tool
  consumer.
- **Recommendation (Codex):**
- **Answer (RobLa):** As "pmgr report"

### 7. What the report contains

The answer to question 5 says to proceed as if ortask is the only task
tracker, which means the report shows all open work, not just TODO.sh's
high-priority list. What remains is its shape. *(Blocks the report.)*

1. Grouped by project, or one list sorted by priority across projects?
2. Does the current `tw` week appear as its own section at the top?
3. Are open subtasks shown, and how deep?
4. Does each task carry a `file:line` reference back to its source?
5. Plain text paged through `less -F` like TODO.sh, or also a `--json` form?

- **Recommendation (Claude):**
  1. Grouped by project, projects in registry priority order, `[#A]` tasks
     first within each project.
  2. Yes: the current week's `tw` task and its open subtasks first, since
     that is what TODO.sh's `THISWEEK` line pointed at.
  3. Open subtasks indented under their parent, at every depth. Projects
     with no open tasks collapse to one line; unreadable sources are listed
     as such so an incomplete report cannot look complete.
  4. Yes, `path:line`, which most terminals and editors can open.
  5. Plain text, paged with `less -F` when stdout is a terminal. No separate
     `--json`; `pmgr list --json` and `ort list --json` already cover it.
- **Recommendation (Gemini):**
  1. Both: a `High Priority` (`[#A]`) section at the top subsorted by project
     (registry priority then name), followed by per-project sections in
     registry priority order, with unreadable/broken/empty projects explicitly
     reported so missing data cannot hide.
  2. Yes: surface the current ISO week's `tw` tasks and their open subtasks at
     the top (either in a dedicated `This Week` section beside `High Priority`
     or as a pinned subsection) so weekly recurring checklists stay prominent.
  3. In per-project sections, show all open subtasks indented under their
     parent at full depth; in the top `High Priority` section, show `[#A]` items
     with their immediate parent context (or open `[#A]` descendants) so
     nested urgent items aren't detached from what they belong to.
  4. Yes: `path:line` (with `~` contraction for readability) on each item or
     project header + `:line` on rows so editors and terminal click-to-open
     handlers land on the exact heading.
  5. Keep plain text as the default (paging with `less -FRX` only when stdout
     is a TTY and unless `--no-pager` is passed), and structure the renderer
     around an in-memory report model so multiple `--layout` / `--format` views
     can be tested easily. For the follow-up machine-friendly yet
     user-reviewable format (per RobLa's note), three candidates are worth
     comparing in `docs/report.md`:
     - **Org (`--format org`):** Directly reviewable in Emacs or `less`,
       preserving `TODO` keywords, `[#A]` priorities, and `[[file:path::line]]`
       links, at the cost of requiring an Org reader for downstream scripts.
     - **YAML (stdlib-emitted subset):** Very clean for humans to scan in a
       pager while remaining directly parseable by `yq`, Python, and other tools,
       with zero runtime dependencies if restricted to a safe emitted subset.
     - **Structured JSON (`--format json`):** Easiest for `jq` and external
       scripts (one report object with `generated_at`, `high_priority`,
       `this_week`, `projects`), though denser for humans to eyeball without
       pretty-printing or filtering.
- **Recommendation (Codex):**
- **Answer (RobLa):** Let's have a section at the top with the high priority
    stuff (subsorted by project) and then each project.  Let's assume that there
    will be different report formats as I try out different ways of displaying
    the data.  No "--json" yet, but that some sort of machine-friendly output
    will be a requirement in the near term, so add a task for creating it, and
    different proposals for the data format in this document.  I want a data
    format that is easy for tools to consume and for users to review.
