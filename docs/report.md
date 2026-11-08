# Consolidated TODO report (t0058)

Goal (RobLa): replace TODO.sh with a useful summary of TODO lists scattered
across projects and other sources. ortask should handle only Emacs Org files
and serve as one component of that broader system.

Recommendation (Codex): build a read-only report that combines Org tasks from
ortask with other sources through separate adapters. Group open work by project,
show priority and state, and retain a source link or file/task reference for
every item so edits happen at the source. Identify missing or unreadable sources
so an incomplete report cannot look complete.

The first useful version should summarize explicitly selected Org files across
projects; broader aggregation belongs outside ortask. Source selection, output
format, and adapters remain to be designed; this note does not specify an
implemented command.

Answer (RobLa): the future interface to my broader desktop ecosystem
should be a "--json" switch, at least at first.  Later, it may be
handy for this to be a library with stable interfaces, but ortask.py
isn't at that level of maturity yet.

## Observed current state (Gemini)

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
- **Recommendation (Claude):**
- **Recommendation (Codex):**
- **Answer (RobLa):**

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
- **Recommendation (Claude):**
- **Recommendation (Codex):**
- **Answer (RobLa):**

### 3. Subtask depth in `pmgr list --json`

`pmgr list` currently emits only top-level tasks per project, while `ort list`
emits the full nested `subtasks` tree (`--root-only` restricts it). What should
`pmgr list --json` include? *(Blocks the `pmgr list --json` shape.)*

- **Recommendation (Gemini):** Include `subtasks` (or an `open_subtasks` count
  on top-level items, with full `subtasks` when `--verbose` is passed) so an
  open subtask under an open parent is not invisible in the cross-project summary.
- **Recommendation (Claude):**
- **Recommendation (Codex):**
- **Answer (RobLa):**

### 4. Unnumbered Org headings (`t0008` dependency)

Do the `.org` files currently read by `TODO.sh` already have `tNNNN` / `twYYWNN`
IDs on their headings, or must `t0058` wait on `t0008` (reading `TODO` headings
without `ortask` IDs)? *(Blocks replacing `TODO.sh` if target files lack IDs.)*

- **Recommendation (Gemini):** Implement the `--json` improvements now with
  `"id": string | null` permitted in the schema, so `t0008` can later populate
  `"id": null` for unnumbered `TODO` headings without a schema break.
- **Recommendation (Claude):**
- **Recommendation (Codex):**
- **Answer (RobLa):**
