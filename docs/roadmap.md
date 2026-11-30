# ortask Roadmap

**Recommendation (Codex).** Deliver these outcomes in order. See
[tasks.org](../tasks.org) for task status and acceptance criteria.

**Recommendation (Gemini).** To reach `t0061` quickly while making dependency
management immediately useful, pull sections 3 and 4 ahead of sections 1 and 2
(`t0016.5.1` is already complete, so nothing in sections 1–2 blocks dependency
UI or tracing) and leave `t0056.4` (completion enforcement) out of the critical
path.

## 1. Finish the everyday terminal workflow

Make `orti` and `ptui` restore the terminal after failures and keep task
editing predictable through save, cancellation, and recovery. Finish direct
state and priority actions, including for subtasks, and add tag editing.
Measure responsiveness on large task files.
(`t0009.6.2`, `t0013`, `t0015`, `t0016`; [interactive workflow](interactive.md))

## 2. Make busy lists easier to work through

Fit short views to their contents, offer fixed-height and full-screen modes,
and finish shared sorting and filtering so users can triage tasks and
projects without losing their place.
(`t0018`, `t0039`; [interactive workflow](interactive.md), [project navigator](ptui.md))

## 3. Show and manage what blocks a task

Build on read-only dependency inspection in `ort show`. First make
prerequisites visible and navigable in `orti`, then support editing them, then
enforce completion rules.
(`t0056.2`–`t0056.4`; [dependency design](dependencies.md))

Recommendation (Gemini): make dependency editing pay off immediately in **both**
`ort` and `orti`, before `t0061` exists:

- **Pure blocker-edit core + `ort` CLI verb:** `t0056.3` needs pure
  `add_blocker` / `remove_blocker` helpers in `ortasklib` anyway (taking task
  IDs or `lLINE`, auto-creating `<prefix>-tNNNN` `:ID:` on the prerequisite via
  `orglib.properties`, reusing any existing `:ID:`, and rejecting self-links and
  cycles). Expose those helpers on `ort` (e.g., `ort dep` or
  `ort block`/`unblock`, one module per subcommand) so shell users and LLM
  agents never hand-author `:ID:` and `ids(...)` drawers, and add `--ready`
  (unblocked open tasks) plus `[blocked]`/`[?]` markers to `ort list` so
  recording blockers immediately answers *"what can I work on right now?"*.
- **Direct `orti` UX aligned with simplified `Properties` (`7cbfcc5`):** Do not
  bring back the `More…` detour or `APPLY`/`CANCEL` draft ceremony that
  `t0016.5.1` just removed. Tighten the fixed padding on `State` and `Priority`
  so `State`, `Priority`, `[Deps …]`, and `[Properties (N)]` all fit on the
  single top metadata row in 80 columns. Ship `t0056.2` and `t0056.3` on one
  flat `MenuView` that stages edits directly in `OrgBuffer` (`Esc` keeps staged
  edits, `C-/` undoes, `Ctrl-S` saves, `e` opens `$EDITOR`), supports **both
  directions** (`a` add prerequisite / "waits on…", `b` add dependent /
  "blocks…", `d` remove), and offers a filterable open-task picker (or typed
  `tNNNN` entry) so linking tasks in a 100+ task file never requires blind
  scrolling or switching workspaces first.
- **Whole-file checks in `ort repair`:** Report dangling `BLOCKER` targets,
  duplicate `:ID:`s, and cycles across the file so graph errors surface before
  tracing.

## 4. Trace a roadmap from a goal

Given a goal task, follow its explicit prerequisites recursively and report
one valid work order: each prerequisite before the tasks that need it, shared
prerequisites once, the goal last, with each task's state and the reason it is
included. Cycles and unresolved references are flagged so an incomplete graph
is visible. (`t0061`; [dependency design](dependencies.md))

Revision (Claude, 2026-11-26, at RobLa's direction): this outcome depends on
section 3's display and editing in `orti`, not just on the resolver. A roadmap
is only as good as its graph, and the graph only gets recorded and corrected
where blockers can be seen and edited. Enforcement (`t0056.4`) is not needed.

**Implemented (t0061):** `ort roadmap [ID ...]` reports a single-file work
order with text and JSON output. With no IDs it uses open, directly tagged
`:goal:` tasks. In `orti`, press `r` in Dependencies to open the current
task's roadmap and Enter to navigate to a step. See
[CLI usage](ortask.md#roadmap) and [interactive usage](interactive.md#goal-roadmap-t0061).
The staged plan below records additional proposals for CLI editing, graph
repair, and cross-project resolution.

### Plan (Claude, revised 2026-11-26)

This plan merges Gemini's and Codex's recommendations below and RobLa's
comments on the open questions (commit `708678c`). It replaces Claude's
earlier stage list. Anything RobLa has not settled is a recommendation.

**Settled in RobLa's comments:**

- Start with one project (one task file).
- Mark goals with a `:goal:` tag.
- Open subtasks block their parent the same way explicit `BLOCKER`s do, at
  every level of the graph, not only at the goal.
- Keep `orti` flat: no `More…` menu (`7cbfcc5`).
- Expose dependency editing in `ort` as well as `orti`, so both use one
  library and cannot drift.
- Goal ordering may start crude and be overhauled later.

**Command name:** `ort roadmap <id>`. Recommended by Codex (question 7); RobLa
is leaning toward it (2026-11-26 conversation). Gemini's `ort trace` text
below predates that. Per RobLa's subcommand pattern, the module would be
`ortask_cmds/roadmap.py`, alongside `projmgr_cmds/`, not
`ortasklib/commands/`.

**Stages, in order:**

1. **Spec `ort roadmap`** in `docs/ortask.md`.
    - By default, prune finished prerequisites, stop following edges there,
      and print how many were omitted; `--all` includes them (Gemini).
    - The "why" for each task is the tasks in the report that need it, e.g.
      `needed by c, e` (Gemini). The order already shows the path to the goal.
    - Mark a report with cycles or unresolved prerequisites as incomplete
      (Codex).
    - Offer text and `--format json`, like `info`.
2. **Pure library in `ortasklib.dependencies`**, tested before any UI.
    - `add_blocker`/`remove_blocker`, shared by `ort` and `orti` (Gemini).
    - A roadmap function built on `inspect_dependencies()`, which already
      finds edges, cycles, and dangling IDs within one file. Edges are
      explicit `BLOCKER`s plus open subtasks. Order: depth-first, each
      task after its prerequisites. Working default (Claude): visit a task's
      `ids(...)` targets in listed order, then its subtasks in outline order,
      since a parent's blockers usually apply to its whole subtree. That
      reproduces `t0061`'s example (b, f, g, i, j, h, c, d, e, a).
    - Record cycles as warnings and keep a partial order. Show IDs that are
      not in the file as unresolved or external nodes (Gemini), so a
      reference like `ffmgr-t0001` is visible before cross-file support.
    - Test that subtask edges apply to every parent in the graph, including
      prerequisites (Codex).
3. **`ort` editing and checks:** a blocker-editing verb, `ort list --ready`
   with `[blocked]`/`[?]` markers, and `ort repair` findings for dangling
   targets, duplicate `:ID:`s, and cycles (Gemini).
4. **`orti`: `t0056.2` and `t0056.3` together** on the flat model, editing
   in both directions with a filterable task picker (Gemini).
5. **`ort roadmap <id>`**, then a roadmap view in `orti`, opened from the
   Dependencies screen, where `Enter` opens a step's workspace (Gemini).
6. **Goals:** `ort roadmap` with no ID covers every open `:goal:` task in
   the file (see the goals section below). Tagging in `orti` waits on tag
   editing (`t0016.5`, section 1); until then, add tags in a text editor or
   Emacs.
7. **Later, across projects:** decide how another file's Org ID resolves
   (prefix convention vs. an ID index over the registry's task files),
   detect ID collisions across files in `pmgr repair`, then build a `pmgr`
   roadmap. Test case: deskmgr `t0013` and its prospective ffmgr
   prerequisites.

**Section order:** Gemini recommends doing sections 3 and 4 before 1 and 2.
Claude agrees that nothing in sections 1 and 2 blocks stages 1–5. Only stage 6
touches section 1 (`t0016.5`), and it has a workaround. The choice is RobLa's.

### Gemini's fast path

Recommendation (Gemini): fastest path to a usable `t0061`.

1. **Pure graph + edit helpers first (`ortasklib.dependencies`):** Implement
   pure `add_blocker`/`remove_blocker` alongside pure `trace_roadmap()` using
   3-color DFS post-order (`unvisited` / `visiting` / `visited`). Recording
   cycle back-edges as warnings instead of aborting lets `trace` still print a
   deterministic partial work order on messy graphs, and keeping missing Org IDs
   as explicit unresolved/external nodes makes cross-project references (such as
   `ffmgr-t0001` in `deskmgr`) visible even before stage 5.
2. **Deliver `t0056.2` + `t0056.3` across `ort` and `orti` together:** Having
   both CLI and TUI editing plus `list --ready` / `orti` `C-t` ready-filtering
   means every blocker recorded while dogfooding already helps daily triage.
3. **Ship single-goal `ort trace <id>` (and `orti` trace view) before `:goal:`
   policy:** Tracing an explicit task ID needs no `:goal:` marker, tag editor,
   or goal-ranking rules. Default to pruning already-terminal (`DONE`/`MOOT`)
   prerequisites (stopping recursion there and noting the omitted count; `--all`
   includes them) so the default report is remaining work, and show immediate
   in-trace dependents (`needed by h`, or `needed by c, e` when shared) as a
   compact, single-line "why". Place the CLI subcommand in its own module
   (`ortasklib/commands/trace.py`). In `orti`, bind a single action in the
   Dependencies screen to push the trace as a navigable `MenuView` where `Enter`
   opens any step's workspace.

### Goals and a project roadmap (proposal)

Idea (RobLa, 2026-11-26 conversation): mark the tasks that represent the
project's goals, e.g. `t0061`. A project's roadmap is then the work needed to
achieve all of its goals, not every task in the file.

Recommendation (Claude), revised 2026-11-26 after RobLa's comments and
Gemini's ID-order point:

- **Marker:** the `:goal:` tag (RobLa's comment on question 1). Only a
  heading that carries the tag itself is a goal. Its subtasks are
  prerequisites of the goal, not goals. See question 1 for how that differs
  from Emacs.
- **Project roadmap:** every open goal's roadmap, merged into one order with
  shared prerequisites listed once. Open tasks not reachable from any goal are
  reported as a count ("not on the roadmap"), not hidden, so the report also
  shows how much work is unplanned.
- **Ordering goals, first version:** no new metadata.
    1. **Dependencies.** A goal that another goal needs comes first.
    2. **Priority cookie.** `[#A]` goals before `[#B]`, and so on.
    3. **Task ID.** Gemini pointed out that `* Tasks` stays in ascending ID
       order, so "heading order" from Claude's earlier draft really means ID
       order, which is the order goals were filed. Ranking by moving headings
       would break that convention.

    `ort roadmap t0056 t0061` takes goals in the order given, which lets you
    rank goals for one run (Gemini). RobLa expects a "goal priority"
    property eventually. That would be our own property, not standard Org,
    so it should wait until the crude order proves annoying, as RobLa
    suggested.

### Open questions

*(Conventions: RobLa and assisting models may add `Recommendation (<Name>): ...`
or `Decision (RobLa): ...` bullets under each question.)*

1. **Goal marker: `:goal:` tag or `:GOAL:` property?**

    - Recommendation (Claude): the tag, for visibility; document that ortask
      does not inherit it.
    - Recommendation (Gemini): `:goal:` tag (non-inherited in ortask, which
      `orglib` already parses on `TodoItem.tags` with zero syntax work), kept
      strictly separate from `t0061`'s first slice since `ort trace <id>` needs
      no marker at all.
    - Comment (robla): Use ":goal:" tag.  I'm not sure what Claude means by
      "document that ortask does not inherit it", though.
    - Reply (Claude): in Emacs, a tag on a heading also applies to every
      heading under it for tag searches (`org-use-tag-inheritance` is on by
      default). An agenda search for `goal` would list `t0056` and each of
      `t0056.1`–`t0056.4`. ortask should count only the tagged heading as a
      goal, and `docs/format.md` should say so. Emacs users who want the same
      result can add `"goal"` to `org-tags-exclude-from-inheritance` in their
      own Emacs config. Org has no in-file setting for this.

2. **How are goals ranked among themselves?**

    - Recommendation (Claude): dependencies, then priority cookie, then heading
      order, as above.
    - Recommendation (Gemini): agree on `dependencies -> priority cookie -> file
      order` as the zero-schema default, **with a caveat**: RobLa's task-file
      convention keeps `* Tasks` headings in ascending `tNNNN` order, so moving
      headings in `* Tasks` to re-rank equal-priority goals violates ID order.
      Prefer explicit `BLOCKER` links, priority cookies, or passing ordered goal
      IDs (`ort trace t0056 t0061`) over moving `tNNNN` headings.
    - Comment (robla): I'm not sure.  We may want to have a "goal priority"
      property for tasks tagged as goals in the future.  The first versions of
      this can have a shitty sort order, and then when I get annoyed by the
      order, I'll overhaul the goal-ordering system.
    - Reply (Claude): Gemini is right about ID order; see the revised goals
      section. First version: dependencies, priority cookie, task ID, or the
      order goals are named on the command line.

3. **Does a goal's trace include its own subtasks?** Subtasks of a goal look
    like parts of it, but structural rules are off by default.
    - Recommendation (Claude): yes for the goal itself (its open subtasks are
      listed before it), no for prerequisites' subtasks unless structural rules
      are enabled.
    - Recommendation (Gemini): keep the default rule uniform across all nodes —
      explicit `BLOCKER`s only, annotating any parent task (goal or prerequisite)
      with `(N open subtasks)` so outline work is visible without changing edge
      semantics, and add `--structural` (or `--subtasks`) to expand open
      subtasks and `ORDERED` predecessors everywhere. Special-casing only the
      root goal becomes inconsistent when one goal blocks another.
    - Comment (robla): subtasks are implicitly blockers for the parent task, and
      should be treated the same way as peer tasks that block the parent.
    - Reply (Claude): adopted in the plan for every node, as Gemini and Codex
      also recommend. This raises question 8.

4. **Should the project roadmap be in `ort` (one file) or `pmgr` (across
    projects)?**
    - Recommendation (Claude): `ort` for one file first; `pmgr` once
      cross-file resolution (stage 5) is decided.
    - Recommendation (Gemini): `ort trace <id>` first, then `ort trace` (all
      `:goal:` tasks in one file), then `pmgr` once cross-file `:ID:` resolution
      is specified; in single-file `ort trace`, still display unknown
      `<prefix>-tNNNN` targets as unresolved/external prerequisites so
      cross-project blockers are immediately legible.
    - Comment (robla): One project at first.

5. **Should `ort` expose CLI dependency editing and ready-task filtering
    alongside `orti` (`t0056.3`)?**
    - Recommendation (Gemini): yes — expose the pure `t0056.3` add/remove
      helpers as an `ort` subcommand (e.g., `ort dep` or `ort block`/`unblock`)
      and add `--ready` plus `[blocked]`/`[?]` markers to `ort list` so building
      and using the dependency graph works smoothly from the shell and for LLM
      agents before `t0061` lands.
    - Comment (robla): Gemini's advice seems sensible, but then again, I don't
      use "ort" subcommands much anymore.  I suppose have ort subcommands working
      and tested is good for making the underlying library more mature and ensure
      that both ort and orti use the same library without drift.

6. **How should `orti` place the Dependencies control now that `t0016.5.1`
    removed `More…` (commit `7cbfcc5`)?**
    - Recommendation (Gemini): keep `7cbfcc5`'s flat 1-level model — tighten
      `State` and `Priority` widths so `State`, `Priority`, `[Deps …]`, and
      `[Properties (N)]` all fit on the single top metadata row within 80
      columns without reintroducing `More…`, and commit `t0056.3` blocker edits
      directly to `OrgBuffer` (`Esc` keeps staged edits, `C-/` undoes, `Ctrl-S`
      saves).
    - Comment (robla): yes, keeping a flat 1-level model sounds good.

7. **What should the command be called?**

    - Recommendation (Codex): use `ort roadmap <id>`. “Roadmap” names the
      ordered plan users get. “Trace” describes following the dependency edges,
      and “map” leaves the output ambiguous. The help line can be “Show a work
      order for a goal.” In prose, use “project roadmap” for this document and
      “goal roadmap” for the report.
    - Recommendation (Codex): mark reports with cycles or unresolved
      prerequisites as incomplete. Only a complete report can claim a valid
      work order. Test that implicit subtask blockers apply to every parent in
      the graph, including prerequisites.
    - Recommendation (Claude): agree with both. RobLa is leaning toward
      `roadmap` (2026-11-26 conversation), and the plan uses it.

8. **Do subtasks block their parent everywhere, or only in `ort roadmap`?**
   `t0056` says structural rules are off by default, as in Emacs
   (`org-enforce-todo-dependencies` is off by default), and `ort show`, the
   `[blocked]` markers, and `t0056.4` enforcement follow that today. RobLa's
   comment on question 3 says subtasks block their parent.

    - Recommendation (Claude): always in `ort roadmap`, because a roadmap is
      about order of work. Keep `[blocked]` for unmet explicit `BLOCKER`s.
      Otherwise nearly every parent in `tasks.org` shows as blocked, and the
      marker stops meaning "waiting on something else". Defer enforcement to
      the structural setting `t0056.4` already has to decide.
    - Recommendation (Claude): also honor `ORDERED` siblings in the roadmap.
      It is an explicit per-heading opt-in, so following it is not a
      surprise.

## Other tracked work

Registry repair, Org parsing, archive policy, and consolidated reporting each
have their own work in [tasks.org](../tasks.org)
(`t0052`, `t0020`, `t0057`, `t0058`).
