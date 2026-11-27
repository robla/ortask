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

Recommendation (Claude): stages, in order.

1. **Spec the report:** verb name (`trace` avoids confusion with this
   document), output, what "why" shows (path back to the goal, or immediate
   dependents), whether finished prerequisites are shown or pruned, and whether
   structural rules (subtasks, `ORDERED`) count. Default: explicit `BLOCKER`s
   only, as `ort show` does today.
2. **`t0056.2`, then `t0056.3`:** see and edit blockers in `orti`
   (`t0016.5.1`, its prerequisite, is done).
3. **Pure trace function** in `ortasklib.dependencies`, built on
   `inspect_dependencies()`, which already resolves edges, cycles, and dangling
   IDs within one file. Ordering rule: depth-first post-order, visiting
   prerequisites in `ids(...)` order. That reproduces `t0061`'s example
   (b, f, g, i, j, h, c, d, e, a) and keeps output stable. Can be built
   alongside stage 2.
4. **`ort` subcommand** with text and `--format json` output, then a roadmap
   view in `orti` opened from the Dependencies screen.
5. **Across files:** decide how a reference to another file's Org ID resolves
   (prefix convention vs. an ID index over the registry's task files), detect
   ID collisions across files in `pmgr repair`, then trace across projects.
   Test case: deskmgr `t0013` and its prospective ffmgr prerequisites.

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

Recommendation (Claude):

- **Marker:** an Org tag, `:goal:`. It shows in the heading, in `ort list`,
  and in `orti`, and Org users already filter by tags. Caveat: Emacs inherits
  tags by default, so an agenda search for `goal` also matches a goal's
  subtasks. ortask would treat `goal` as not inherited. The alternative, a
  `:GOAL: t` property, is not inherited by default but is hidden in the drawer.
  Either way, editing it in `orti` waits on tag editing (`t0016.5`) or uses the
  Properties screen.
- **Project roadmap:** the union of every open goal's trace, merged into one
  order with shared prerequisites listed once. Open tasks not reachable from
  any goal are reported as a count ("not on the roadmap"), not hidden, so the
  report also shows how much work is unplanned.
- **Ordering goals:** use what Org already has, in this order:
  1. **Dependencies.** A goal that is a prerequisite of another goal comes
     first. No ranking needed.
  2. **Priority cookie.** Coarse: `[#A]` goals before `[#B]`, and so on.
  3. **Heading order.** Among goals of equal priority, the one higher in
     `* Tasks` comes first. Ranking goals then means moving headings, which
     is ordinary Org editing (`M-<up>`/`M-<down>` in Emacs).

  This needs no new metadata. If most goals end up `[#A]`, heading order
  carries the ranking; a numeric rank property would be a private Org
  extension, which `docs/format.md` asks us to avoid. A file can also widen
  its priority range with Org's `#+PRIORITIES:` line, but that changes the
  scale for every task, not only goals.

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

## Other tracked work

Registry repair, Org parsing, archive policy, and consolidated reporting each
have their own work in [tasks.org](../tasks.org)
(`t0052`, `t0020`, `t0057`, `t0058`).
