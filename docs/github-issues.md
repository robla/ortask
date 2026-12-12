# GitHub Issues Two-Way Sync (`t0060`)

**Status: proposed (`t0060` filed; `t0060.1` open to finalize this specification).**

This document proposes commands on `ort` to create a `tasks.org` from GitHub
Issues and then synchronize individual issues or a configured set. GitHub is
the upstream in scope for v1.

## GitHub Issues Data Model & Customizability

On GitHub, the repository-level tracker is called **GitHub Issues** (plural),
and each item is an **issue**. (`Task` is one of the default *Issue Types*,
alongside `Bug` and `Feature`.)

### Core issue state is binary

At the repository issue level, GitHub does **not** allow admins to invent
arbitrary workflow states like `IN_REVIEW` or `QA`:

- **`state`** is strictly **`open`** or **`closed`**.
- **`state_reason`** refines transitions and closure cause:

    - `completed` — fixed or finished (`closed`)
    - `not_planned` — won't fix / out of scope (`closed`)
    - `duplicate` — duplicate of another issue, optionally linked via
      `duplicate_issue_id` (`closed`)
    - `reopened` — previously closed and reopened (`open`)
    - `null` — newly opened (`open`)

This maps cleanly onto `ortask`'s standard keywords:

| GitHub `state` | GitHub `state_reason` | `ortask` state |
|---|---|---|
| `open` | `null` / `reopened` | `TODO` |
| `closed` | `completed` | `DONE` |
| `closed` | `not_planned` / `duplicate` | `MOOT` |

### Where admins can add custom "states" and structure

Confusion about GitHub issue states usually comes from three adjacent layers
that sit *alongside* an issue's core `open`/`closed` state:

1. **GitHub Projects (v2) `Status` field:** A Project board or table defines a
   customizable single-select `Status` field (defaults: `Todo`, `In Progress`,
   `Done`, or `Backlog` depending on template). Admins can add arbitrary custom
   options (`Blocked`, `Needs Review`, etc.). However, a Project lives outside
   the repository, and one issue can belong to zero, one, or multiple Projects,
   each with its own independent `Status`.
2. **Organization / Account Issue Types and Issue Fields:** Admins can define
   up to 25 **Issue Types** (defaults: `Task`, `Bug`, `Feature`) and up to 25
   custom **Issue Fields** (`single-select`, `multi-select`, `text`, `number`,
   `date`; defaults include `Priority`, `Effort`, `Start date`, `Target date`).
   An organization admin *can* create a custom single-select workflow field
   here.
3. **Labels:** Free-form repository tags (`status:blocked`, `triage`, `wontfix`),
   still the most common lightweight way to express sub-states in repositories
   without Projects.

GitHub also natively supports **Sub-issues** (parent/child hierarchies) and
**Issue Dependencies** (`blocked_by` relationships) via REST and GraphQL.

**Recommendation (Gemini):** Base v1 synchronization strictly on core `state` +
`state_reason` and repository labels (mapped to Org `:tags:`). Treat GitHub
Projects `Status`, org-level Issue Fields/Types, sub-issues, and `blocked_by`
dependencies as optional follow-on layers rather than v1 prerequisites.

## Proposed Git-Like Sync Architecture

A simple 2-way comparison (`local` vs. `remote`) cannot tell whether a
difference was caused by a local edit or a remote edit. Mirroring Git's
remote-tracking branch model solves this with a **3-way merge** over three
snapshots: **Base** (at last sync), **Local** (`tasks.org`), and **Remote**
(cached from GitHub).

### CLI and upstream interface

**RobLa's current preference:** Route `fetch`, `merge`, `pull`, and `push`
through `ort`, with a convention for talking to an upstream. Keep v1 focused
on GitHub. The module names below are tentative.

**Recommendation (Codex):** Start with two modules and one configured upstream
per task file.

- `ortasklib/upstreams.py` defines the issue records and operations the sync
  commands need, starting with fetching issues, creating issues, and updating
  changed fields. Test the sync commands with a fake upstream.
- `ortasklib/upstream_github.py` handles GitHub API requests, pagination and
  GitHub issue references, and translates GitHub fields to and from the
  shared records.

The sync commands own the three-way merge, local ID allocation, and Org edits.
Select GitHub directly in v1. Revisit the shared interface if a second upstream
is implemented.

### Storage and identity boundaries

- **In `tasks.org` (human-visible identity):** Link synced tasks using standard
  `:PROPERTIES:` drawers (for example `:GH_ISSUE: owner/repo#123` and optional
  `:GH_URL:`), while keeping `ortask`'s `tNNNN` heading ID as the stable local
  primary key.
- **In `$XDG_STATE_HOME/ortask/ext/gh/<repo>/` (machine sync state):** Store
  `remote.json` (last fetched snapshot), `base.json` (last synced snapshot),
  and HTTP `ETag` / `since` cursors. Keeping sync snapshots out of `tasks.org`
  avoids noisy diffs in the Org file. The state directory is provisional.

**RobLa's preference for import:** Align local task numbers with GitHub issue
numbers where possible on the first import.

**Recommendation (Codex):** For the initial import from one repository, map
`#123` to `t0123` when that ID is available. Preserve gaps and reserve all
available matches in the batch before assigning fallback IDs. Treat previously
used IDs, including archived ones, as occupied and show fallback assignments in
the import preview. Match future syncs by `:GH_ISSUE:` and keep local IDs stable.

### Initial import

**RobLa's first milestone:** Create a new `tasks.org` from an upstream issue
tracker.

**Recommendation (Codex):** Call the command `ort import`, for example
`ort import https://github.com/owner/repo`. Apply the configured discovery
filter, preview the issue-to-task mapping, and require a new destination file.
Record each imported issue's link and initialize its sync base from the same
snapshot so later pulls and pushes can detect changes on either side.

Run `ort import --dry-run` from a clone to preview, then `ort import` to
create `tasks.org` at the worktree root. The command discovers a GitHub
remote or accepts an explicit repository. It defaults to importing open and
closed issues and supports `--state`, `--label`, and `--assignee` filters.
It stores descriptions as Org fixed-width text.

The initial remote and merge base share a JSON snapshot in
`$XDG_STATE_HOME/ortask/imports/` (default `~/.local/state/ortask/imports/`).
The `#+ORTASK_IMPORT_BASE:` keyword in the task file identifies that snapshot
by its SHA-256 digest. A preview writes neither file.

Reserve `ort export` for writing a standalone file if a use case emerges.
Publishing a task to GitHub belongs to `ort push --new <task-id>`.

### Single-issue and sparse sync

**RobLa's requirements:** A user can pull or push an individual issue. Users
also need sparse sync for issues relevant to their local task file.

**Recommendation (Codex):** Use the same verbs for both scopes.

| Invocation | Scope |
|---|---|
| `ort pull t0123` | Fetch and merge only the issue linked to `t0123`. |
| `ort push t0123` | Check and update only the issue linked to `t0123`. |
| `ort pull` | Refresh linked issues in scope and discover new issues matching the configured filter. |
| `ort push` | Push pending changes to linked issues in scope. |

Resolve an explicit task ID through its `:GH_ISSUE:` reference and address
that issue directly. Update only that issue's cached snapshot or merge base
as appropriate. An unlinked task requires explicit publication via
`ort push --new <task-id>`.

Use the same discovery filter for initial import and batch pull. A linked
issue stays eligible for sync after it closes or stops matching the filter,
for example after reassignment. Let users explicitly exclude linked issues
from batch sync. Build single-issue pull and push after import, then reuse
their issue-level behavior for sparse batches.

### Command surface

1. **`ort fetch`** *(read-only against `tasks.org`)*

    - Queries GitHub for issues matching the configured sync scope (using
      `If-None-Match` / `since` to minimize API cost) plus any already-linked
      issues.
    - Filters out Pull Requests (GitHub's REST `/issues` endpoint returns PRs
      with a `pull_request` object).
    - Updates `remote.json` and prints a concise summary of remote changes
      (e.g., `#42 closed (not_planned)`, `#45 opened`, `#12 title updated`).

2. **`ort status`** *(Recommendation (Codex))*

    - Compares `local` vs. `base` (unpushed local edits) and `remote` vs. `base`
      (unmerged remote edits), analogous to `git status -sb`.
    - Shows the configured upstream. The separate `diff` command is still
      an option.

3. **`ort merge`** (and **`ort pull`** = `ort fetch` + `ort merge`)

    - Performs a **field-level 3-way merge** (`title`, `state`/`state_reason`,
      `labels` ↔ `:tags:`, `body`, etc.) for each linked issue:

        - Unchanged on both sides, or changed identically → no-op.
        - Changed on **remote only** → fast-forward locally using surgical
          Org-preserving edits (`ortasklib` / `textbuffer`).
        - Changed on **local only** → keep local edit pending for `push`.
        - Changed differently on **both sides** → **conflict**.

    - **New remote issues:** Create new `TODO` headings under `* Tasks` (or a
      configured target subtree) with `:GH_ISSUE:` recorded.
    - Updates `base.json` for fields now matching `remote.json`.
    - **Recommendation (Gemini):** Support `--dry-run` everywhere, and default to
      refusing a conflicting merge with a clear field-level diff (or resolving
      via explicit `--ours` / `--theirs` / interactive prompt) rather than
      silently writing conflict markers into `tasks.org`.

4. **`ort push`**

    - **Non-fast-forward guard:** Verify that `remote` has not diverged from
      `base` for any issue being pushed (checking live `updated_at` / `ETag` if
      needed). If remote changed, refuse and instruct the user to `pull` first
      (unless `--force`).
    - Compute `local` vs. `base` diffs and apply:

        - **Linked issues:** `PATCH` only the modified fields (`title`, `body`,
          `state`, `state_reason`, `labels`).
        - **Unlinked local tasks:** **Recommendation (Gemini):** Never
          auto-publish every local task in `tasks.org` on `push`. Require explicit
          opt-in (such as a `:gh:` tag, a dedicated subtree, or `push --new <id>`)
          before `POST`ing a new issue and writing `:GH_ISSUE:` back into the
          task's `:PROPERTIES:` drawer.

    - Updates `base.json` on success.

## Prerequisites for two-way sync

RobLa filed two native features for `ort` and `orti` that block `t0060` and
`t0060.5`. Both should work for local tasks and account for imported data.

- **`t0062` — Add native task attribution metadata to ort and orti.**
  Keep authors and timestamps with the task.
- **`t0063` — Add native task comments with attribution to ort and orti.**
  Keep comment text, authors, timestamps, and stable source references with
  the task.

**Recommendation (Codex):** Store issue attribution in the task's property
drawer and comments as plain child headings under a comments heading, with
a property drawer per comment. For GitHub imports, retain the login and UTC
timestamps and use the GitHub comment ID to match updates to existing
comments. The native tasks will define the storage format.

**Decisions (RobLa, 2026-12-11):** the task's requester is `REPORTER` (`t0062`)
and a comment's writer is `AUTHOR` (`t0063`). An imported comment's GitHub ID
is `SOURCE_ID`. Timestamps are converted to local time, with the zone kept in
`CREATED_TZ`. Local notes get a dedicated `Local notes` heading.

**Additional recommendations (Codex):**

- **Shared description and local notes.** Give the linked task a description
  that round-trips GitHub Markdown and a separate place for Org-only notes.
  Show both in `ort` and `orti`. Only the shared description is eligible for
  publication.
- **Visible issue link.** Show the linked repository and issue number in the
  task view. Detect duplicate links before syncing. Retain the association
  through archiving so a reopened issue can be matched to its existing task.
- **Per-task preview and conflict resolution.** Show incoming and outgoing
  changes by field. For conflicts, show the base, local, and GitHub values and
  let the user select or edit the result. Start with the CLI preview and reuse
  its change plan for a later `orti` view.
- **Safe application and retries.** Protect unsaved `orti` edits when a pull
  updates the task file. Check remote freshness before a push and record
  results per issue so a retry after a partial batch can resume from the
  completed work.

## Implementation sequence

**Recommendation (Codex):** After the initial import, implement native
attribution and comments and extend import to use them. Start write-capable
sync with title and state on a single linked issue. Enable description writes
once the shared description round-trips safely. Stage labels, comment posting,
and batch writes as later work.

- **`t0060.2` — Create a new tasks.org from GitHub Issues**

    - Add the GitHub transport, issue selection, initial ID mapping and
      preview, link properties, and initial sync snapshots.

- **`t0060.5` — Import GitHub issue attribution and comments into the native Org format**

    - After `t0062` and `t0063`, map issue attribution and comments into the
      native format for reading. Keep imported descriptions, comments, and
      local notes distinct.

- **`t0060.3` — Pull and push a single linked GitHub issue**

    - Read the linked issue directly, merge with its own base, check remote
      freshness before pushing, and constrain writes to the selected issue
      and task.

- **`t0060.4` — Synchronize a sparse set of GitHub issues**

    - Share discovery filters with import, refresh linked issues, and apply
      pull and push to the configured set. Report sync status for that set.

Explicit publication, posting comments, and optional metadata and graph
interoperability remain follow-up scope. The latter includes sub-issues,
dependency mapping, and GitHub Projects fields.

## Plan for `t0060.3`: single-issue pull and push

**Status:** implemented 2026-12-11; see `pull` and `push` in `docs/ortask.md`.
`import` now also writes labels as tags and records them in the snapshot, and
writes an empty description line as a bare `:`.

**Recommendation (Claude, 2026-12-11),** revised for RobLa's decisions of the
same day (open questions 4, 6, 7, and 8).

**Commands.** `ort pull ID` and `ort push ID` are new verbs, each in its own
module, registered alphabetically in the parser, help, and completion. Both
accept a task ID or `lLINE` and `--dry-run`, which prints the plan and writes
nothing. The task's `GH_ISSUE` names the issue, and only that issue is read or
written. A task without `GH_ISSUE` is an error; publishing a new issue
(`push --new`) is out of scope.

**Fields in v1.**

| Field | Pull | Push |
|---|---|---|
| Title | yes | yes |
| State | yes | yes |
| Description (fixed-width block) | yes | yes |
| Labels ↔ `:tags:` | yes | yes |
| Comments | appends new ones by `SOURCE_ID`; reports remote edits | no |

- Title: strip import's tag-protection character so it never reaches GitHub.
- State: `TODO` ↔ open, `DONE` ↔ closed as completed, `MOOT` ↔ closed as not
  planned. A remote `duplicate` maps to `MOOT`.

**Merge base.** Today's base is one content-addressed import snapshot named in
the file's `#+ORTASK_IMPORT_BASE:` header. Per-issue sync keeps one file per
issue instead, at `$XDG_STATE_HOME/ortask/ext/gh/<owner>/<repo>/issues/<N>.json`,
seeded from the import snapshot on an issue's first sync. Pull and push rewrite
only that issue's file; the Org header does not change.

**`ort pull ID`.**

1. Fetch the one issue, and its comments when it has any.
2. Compare each field across base, local, and remote: unchanged or changed
   identically → nothing; remote only → apply locally; local only → leave for
   push; both, differently → conflict.
3. Compute the whole plan before writing. On any conflict, print each field's
   base, local, and remote values and write nothing, neither the task file nor
   the base.
4. Otherwise apply with the existing helpers (`change_text`, `change_state`, a
   description-block replacement, `comment_block`) inside the task's own lines,
   then update that issue's base.

**`ort push ID`.**

1. Fetch the issue live. If any synced field changed on GitHub since the base,
   refuse and tell the user to pull first.
2. `PATCH` only the fields that changed locally (title, state, description,
   labels), then store GitHub's response as the new base.
3. GitHub has no conditional writes for issues, so a narrow race remains
   between the check and the `PATCH`; the command reference says so.

**Authentication.** Pull works unauthenticated, like import. Push needs
credentials; see decision 1.

**Code.** `upstream_github.py` gains `fetch_issue`, `fetch_issue_comments`, and
`update_issue`. A new `ortasklib/githubsync.py` holds the base store, field
extraction from the task, and the merge plan. The command modules only print
and set exit codes.

**Tests,** using the existing fake HTTP layer:

- each plan case: remote only, local only, identical, conflict
- a conflict leaves the file and the base untouched
- push refuses when GitHub changed since the base
- push sends only changed fields
- the state mappings, label/tag mapping, and tag-protected titles round-tripping
- a description round-trips through the fixed-width block unchanged
- new comments are appended once; `--dry-run` writes nothing

**Docs.** `pull` and `push` sections in `docs/ortask.md`; status here.

**Decisions (RobLa, 2026-12-11):**

1. **Push authentication** (open question 7): `GH_TOKEN` or `GITHUB_TOKEN`,
   falling back to `gh auth token`.
2. **Conflict resolution** (open question 6): refuse with a field-by-field
   report, with `--ours`/`--theirs`.
3. **What syncs** (open questions 4 and 8): title, state, description, and
   labels both ways; comments pull-only. This replaces Claude's
   recommendation that push send only title and state.

## Plan for `t0060.4`: sparse batch sync

**Status:** implemented 2026-12-11; see `pull`, `push`, and `status` in
`docs/ortask.md`. The `since` cursor and the list of skipped issues live per
task file in `$XDG_STATE_HOME/ortask/ext/gh/<owner>/<repo>/files/`. Without a
cursor, batch pull reads every issue once. A pull that finds a conflict
records GitHub's values beside the base, which is how `status` reports
`behind` offline. `import` writes the scope line and seeds the cursor; an
import with the default `--state all` writes `state=open`, per decision 4.

**Recommendation (Claude, 2026-12-11),** with RobLa's decisions of the same day
at the end. Builds on the `t0060.3` plan above: per-issue bases, the
field-level merge, and push's freshness check are reused unchanged.

**Scope.** One Org keyword at the top of the task file names the repository
and filters:

```org
#+ORTASK_GITHUB: electorama/awt state=open label=bug assignee=robla
```

`ort import` writes it, and editing it by hand changes the scope. It follows
the existing `#+ORTASK_IMPORT_BASE:` keyword and keeps the scope visible. The
default state is `open`, per Codex's recommendation for later pulls (the
initial import's open-and-closed default is RobLa's decision above).

**Exclusion.** `:GH_SYNC: no` on a linked task keeps it out of batch pull and
push. Explicit `ort pull ID` and `ort push ID` still act on it.

**`ort pull` (no ID).**

1. One listing, `/issues?state=all&since=<cursor>`, returns every issue
   changed since the last pull, filter or not, so linked issues refresh
   without a request each. The cursor lives in the sync state directory,
   seeded from the import time, and advances only after a successful pull.
2. Sort the results: linked → the `t0060.3` per-issue merge; unlinked and
   matching the filter → new tasks, using import's rendering and ID allocation
   (`#123` → `t0123` when free); anything else → ignored.
3. One repository-wide comment listing with the same `since` appends new
   comments to linked tasks.
4. Plan every issue first, then write all clean changes in one atomic write.
5. Skip any issue with a conflict and print its field-by-field report. Its
   base does not move, so a later pull retries it. Exit 2 if any were skipped.
6. Linked tasks in the archive are reported when their issue changes (for
   example "#12 reopened"); the archive is not written.

**`ort push` (no ID).** Push each linked task whose synced fields differ from
its base, with the same freshness check as `push ID`. Each issue's base is
updated as soon as its push succeeds, so after a partial failure a rerun
resumes with what remains. List failures and exit nonzero. Unlinked tasks are
never published.

**`ort status`.** Offline: no network calls. One line per linked task:
`ahead` (local changes not pushed), `behind` (remote changes from the last
pull not merged), `conflict`, or `excluded`, plus the repository, filter, and
last pull time.

**Code.** `githubsync.py` gains a batch planner around the per-issue merge and
the cursor. `upstream_github.py` gains `since` on both listings. `pull`, `push`,
and the new `status` are command modules, registered alphabetically. `import`
writes `#+ORTASK_GITHUB:`.

**Tests,** using the fake HTTP layer:

- the `since` cursor advances only after a successful pull
- an out-of-filter linked issue is still refreshed
- new matching issues get the right IDs
- mixed conflicting and clean issues apply only the clean ones, in one write
- excluded tasks are skipped
- a partial push failure resumes
- `status` makes no network calls

**Decisions (RobLa, 2026-12-11):**

1. **Where the scope lives:** the `#+ORTASK_GITHUB:` keyword.
2. **The exclusion property:** `:GH_SYNC: no`.
3. **Conflicts in a batch:** apply clean issues and skip conflicting ones.
4. **Pull's default state filter** (open question 3): open issues.

## Open questions

*(Conventions: RobLa and assisting models may add `Recommendation (<Name>): ...`
or `Decision (RobLa): ...` bullets under each question.)*

1. **How should the sync commands and GitHub-specific code be organized?**

    - Context: `docs/extensions.md` describes independently invoked
      extensions and leaves `ort <name>` → `ort-<name>` dispatch open.
    - Recommendation (Gemini): Build it as an extension command (`ortask-gh`,
      optionally reachable via `ort gh` if `ort-<name>` PATH dispatch is added),
      importing `ortasklib` / `orglib` / `textbuffer` rather than baking GitHub
      network logic into `ortask.py` core.
    - Current preference (RobLa): Put the verbs directly on `ort` and route
      them through core. Keep the design focused on GitHub and consider a small
      upstream interface.
    - Recommendation (Codex, revised): Use the module split above. Reconcile
      the extension guidance in `docs/extensions.md` when finalizing this design.
    - Decision (RobLa, 2026-12-11): Put the sync verbs directly on `ort`, using the module split
      above.

2. **What is the mapping between a `tasks.org` file and GitHub repositories?**

    - Context: A repo-local `tasks.org` usually maps 1:1 to that git repo's
      GitHub origin. An umbrella or personal `tasks.org` might track issues from
      multiple `owner/repo` targets (which `:GH_ISSUE: owner/repo#123` already
      supports per-task, though `fetch` needs to know which repos to poll).
    - Recommendation (Gemini): Default to the current repository's GitHub remote
      (1:1), while allowing an explicit repo list in config (or `projects.org`
      extension section per `docs/extensions.md`) and always storing the
      qualified `owner/repo#N` in `:GH_ISSUE:`.
    - Recommendation (Codex): Use one GitHub repository per `tasks.org` in v1.
      Default to an unambiguous GitHub origin and allow an explicit override.
      Follow the initial-import ID allocation and stable link rules under
      “Storage and identity boundaries.”
    - Decision (RobLa, 2026-12-11): One GitHub repository per task file in v1.

3. **What sync filter governs which remote issues are pulled into `tasks.org`?**

    - Context: Pulling every historical closed issue from a large repo would
      flood `tasks.org`. Conversely, if the filter is `state=open` only, an issue
      that closes remotely must *still* be fetched individually (or via `since`)
      so already-linked tasks in `tasks.org` transition to `DONE`/`MOOT`.
    - Recommendation (Gemini): Default `fetch` scope to open issues (configurable
      with query filters such as `assignee:@me` or label filters), *plus* always
      refreshing any issue IDs already linked in `tasks.org` so remote closures
      propagate locally.
    - Decision (RobLa): Include open and closed issues by default in the initial
      import.
    - Recommendation (Codex): For subsequent batch pulls, discover open issues
      by default and allow explicit label and assignee filters. Refresh already-linked issues
      regardless of state or filter membership, including links held in the
      archive. Report inaccessible issues separately and preserve their local
      state. Make historical closed-issue discovery opt-in.
    - Decision (RobLa, 2026-12-11): Batch pull discovers open issues by default; closed-issue
      discovery is opt-in. Linked issues refresh regardless.

4. **How should issue descriptions (`body`) and comment threads relate to Org
   task bodies?**

    - Context: A GitHub issue has one editable Markdown `body` plus an
      append-only stream of comments from multiple authors. An Org task has one
      body (often holding local notes, links, or subtasks) and optional drawers.
      Also, GitHub uses Markdown while `tasks.org` uses Org markup.
    - Recommendation (Gemini): In v1, sync only the issue `body` (keeping raw
      text without lossy Markdown↔Org auto-conversion, or delimiting a synced
      description region so local Org notes are preserved), and keep comments
      read-only via `show`/`fetch` or posted explicitly via a separate `comment`
      command rather than mixing comments into the synced `body`.
    - Recommendation (Codex): Keep the GitHub description in a dedicated region
      that round-trips Markdown and protects Org structure. Keep local notes,
      drawers, and subtasks outside that region. If a reversible representation
      is unavailable, ship title and state sync first and defer body writes.
      Leave comment sync for a follow-up.
    - Decision (RobLa, 2026-12-11): The description syncs both ways, from the fixed-width block.
      Comments are pull-only.

5. **How should a local `tasks.org` task opt in to being published as a new
   GitHub issue on `push`?**

    - Context: Local `tasks.org` files routinely mix private/internal chores with
      tasks meant for a public issue tracker. Auto-creating GitHub issues for
      every unlinked `TODO` would be dangerous.
    - Recommendation (Gemini): Require explicit opt-in—either an explicit `:gh:`
      tag (or `:GH_REPO:` property) on the task, or an explicit `push --new <id>`
      command—and print a confirmation/dry-run plan before creating remote
      issues.
    - Recommendation (Codex): Require `push --new <task-id>` for each new
      issue. Show the target repository and exact outbound title, description,
      and labels in the preview. Send only the dedicated GitHub description
      region as the issue body. Record the returned issue reference after
      creation. If the remote outcome is uncertain, require reconciliation
      before retrying creation.
    - Decision (RobLa, 2026-12-11): Publish with an explicit `ort push --new <task-id>` per task,
      as Codex recommends.

6. **How should 3-way merge conflicts be presented and resolved?**

    - Context: When both `tasks.org` and GitHub modified the same field (e.g.,
      `title`, `state`, or `body`) since `base.json`, writing `<<<<<<<` markers
      into `tasks.org` risks breaking Org outline/drawer parsing until manually
      cleaned up.
    - Recommendation (Gemini): Abort the conflicting field/task merge before
      writing `tasks.org`, print a clear 3-way diff (`base` / `local` /
      `remote`), and let the user resolve with `--ours`, `--theirs`, or an
      interactive per-field prompt.
    - Recommendation (Codex): Compute the full merge plan before writing. If
      any field conflicts, show the task ID, GitHub reference, field, and
      base/local/remote values, then leave the task file and merge base
      untouched. Resolve by explicit field selection and recompute the plan
      against current inputs before applying it. Keep conflict output outside
      the Org source.
    - Decision (RobLa, 2026-12-11): Refuse and report base, local, and remote per field; allow
      resolution with `--ours` and `--theirs`.

7. **Which GitHub transport and authentication mechanism should v1 use?**

    - Context: Shelling out to `gh api` reuses `gh auth` credentials (OAuth/PAT,
      Enterprise hosts) with zero auth code, at the cost of requiring the `gh`
      CLI binary. Using Python stdlib `urllib.request` with `GH_TOKEN` /
      `GITHUB_TOKEN` keeps zero external runtime dependencies, matching
      `ortask`'s core philosophy.
    - Recommendation (Gemini): Wrap `gh api` first (or use a thin transport
      abstraction that prefers `GH_TOKEN` + `urllib` when set and falls back to
      `gh api`, or vice versa) so auth and Enterprise host config work cleanly
      without reinventing credential storage.
    - Recommendation (Codex, revised): Use the public GitHub REST API directly
      for the initial read-only import so it works without `gh`. For
      authenticated sync, consider `gh api` to reuse GitHub CLI authentication.
      See the [GitHub CLI reference](https://cli.github.com/manual/gh_help_reference).
    - Decision (RobLa, 2026-12-11): `GH_TOKEN` or `GITHUB_TOKEN`, falling back to `gh auth
      token` when the `gh` CLI is installed.

8. **Should v1 map anything beyond `state`/`state_reason` and `:tags:` (such as
   Priority, Assignees, or GitHub Projects `Status`)?**

    - Context: Ortask has `[#A]`/`[#B]`/`[#C]` priorities and `BLOCKER`
      properties (`t0056`), while GitHub Projects has `Status` and orgs have
      `Priority` Issue Fields—none of which exist consistently across repos.
    - Recommendation (Gemini): Keep v1 minimal: `title`, `state`/`state_reason`,
      `labels` ↔ `:tags:`, and `body`. Defer assignees, milestones, Projects v2
      `Status`, Issue Fields, and sub-issues/`blocked_by` to follow-up work.
    - Recommendation (Codex): Sync title and state first, with opt-in label
      mappings and description sync once it can round-trip safely. Preserve
      local-only tags and remote labels outside the mapping. Defer priorities,
      assignees, milestones, Projects status, Issue Fields, sub-issues, and
      dependencies to follow-up work.
    - Decision (RobLa, 2026-12-11): Map GitHub labels to Org `:tags:` in v1, beyond title and
      state. Defer the rest.
