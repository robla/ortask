# ortask Roadmap

**Recommendation (Codex).** Deliver these outcomes in order. See
[tasks.org](../tasks.org) for task status and acceptance criteria.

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
2. **How are goals ranked among themselves?**
   - Recommendation (Claude): dependencies, then priority cookie, then heading
     order, as above.
3. **Does a goal's trace include its own subtasks?** Subtasks of a goal look
   like parts of it, but structural rules are off by default.
   - Recommendation (Claude): yes for the goal itself (its open subtasks are
     listed before it), no for prerequisites' subtasks unless structural rules
     are enabled.
4. **Should the project roadmap be in `ort` (one file) or `pmgr` (across
   projects)?**
   - Recommendation (Claude): `ort` for one file first; `pmgr` once
     cross-file resolution (stage 5) is decided.

## Other tracked work

Registry repair, Org parsing, archive policy, and consolidated reporting each
have their own work in [tasks.org](../tasks.org)
(`t0052`, `t0020`, `t0057`, `t0058`).
