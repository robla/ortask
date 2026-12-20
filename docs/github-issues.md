# GitHub Issues sync

## NAME

`ort import`, `ort pull`, `ort push`, `ort status` — create a task file from
GitHub Issues and keep it in two-way sync.

## SYNOPSIS

```
ort import [REPOSITORY] [--dry-run] [--state all|open|closed] [--label LABEL] [--assignee LOGIN]
ort pull [ID] [--dry-run] [--ours | --theirs]
ort push [ID] [--dry-run]
ort status
```

## DESCRIPTION

`import` creates a new task file from a repository's issues. After that, the
Org file and GitHub are peers: `pull` brings GitHub's changes into tasks,
`push` sends local changes to GitHub, and `status` reports which side is ahead
without using the network. With an ID, `pull` and `push` act on that one
task's issue. Without one, they act on every linked task in the file's scope.

Sync is a three-way merge. Each field is compared with its **merge base**, the
value at the last sync. A field changed on one side only goes to the other
side. A field changed differently on both sides is a **conflict**: nothing is
written for that issue until it is resolved with `--ours` or `--theirs`.

`docs/ortask.md` is the full reference for each command.

## TASK FORMAT

```org
#+ORTASK_GITHUB: electorama/awt state=open label=bug
* Tasks
** TODO t0012 Crash on save  :bug:
:PROPERTIES:
:GH_ISSUE: electorama/awt#12
:GH_URL: https://github.com/electorama/awt/issues/12
:CREATED: [2026-11-03 Tue 09:15]
:CREATED_TZ: -0800
:REPORTER: octocat
:END:

: The issue description, as fixed-width lines.
*** Comments
**** hubot [2026-11-04 Wed 10:02]
:PROPERTIES:
:AUTHOR: hubot
:CREATED: [2026-11-04 Wed 10:02]
:CREATED_TZ: -0800
:SOURCE_ID: 1234567890
:GH_URL: https://github.com/electorama/awt/issues/12#issuecomment-1234567890
:END:
: A comment, as fixed-width lines.
*** Local notes
Org-only text. Never imported, never published.
```

- `#+ORTASK_GITHUB:` is the file's **scope**: one repository, then `state=`
  (`open`, the default; `closed`; or `all`), any number of `label=`, and an
  optional `assignee=`. Quote values with spaces: `label='needs review'`.
- `GH_ISSUE` links a task to its issue. The task ID stays the local key;
  `import` uses `t0123` for issue `#123` when that ID is free.
- `:GH_SYNC: no` leaves a linked task out of batch `pull` and `push`.
- Times are local, with the UTC offset in `CREATED_TZ`: Org timestamps have no
  time zone.

## FIELDS

| Field | Org | Pull | Push |
|---|---|---|---|
| Title | heading text | yes | yes |
| State | `TODO` ↔ open; `DONE` ↔ closed as completed; `MOOT` ↔ closed as not planned or duplicate | yes | yes |
| Description | the leading fixed-width block | yes | yes |
| Labels | heading tags | yes | yes |
| Comments | `Comments` heading, matched by `SOURCE_ID` | new ones appended | no |

Labels that are not valid Org tags (for example `needs review`) stay on
GitHub and are kept when tags are pushed. Comments edited on GitHub are
reported, not rewritten.

## BATCH PULL

`ort pull` without an ID reads every issue changed since the last batch pull,
in one listing. Linked tasks are merged whatever the filter says, so a closed
or relabelled issue still updates its task. An unlinked issue that matches the
scope becomes a new task at the end of `* Tasks`. Conflicting issues are
skipped, reported, and fetched again by the next batch pull. A linked task in
the archive file is reported when its issue changes; the archive is not
written.

## FILES

`$XDG_STATE_HOME` defaults to `~/.local/state`.

- `$XDG_STATE_HOME/ortask/imports/<sha256>.json` — the snapshot an import
  started from, named in the file's `#+ORTASK_IMPORT_BASE:` line.
- `$XDG_STATE_HOME/ortask/ext/gh/<owner>/<repo>/issues/<N>.json` — one issue's
  merge base, seeded from the import snapshot, and GitHub's values when a pull
  could not merge them.
- `$XDG_STATE_HOME/ortask/ext/gh/<owner>/<repo>/files/<key>.json` — per task
  file: when the last batch pull started, and the issues it skipped.

## ENVIRONMENT

`GH_TOKEN`, `GITHUB_TOKEN`
:   A GitHub token. `import` and `pull` use it when set and otherwise read
    public repositories anonymously. `push` requires credentials: one of
    these, else `gh auth token` from a logged-in GitHub CLI.

## EXIT STATUS

`0` on success. `1` on an error, including a refused or failed push. `2` when
`pull` leaves a conflict unresolved.

## LIMITATIONS

- One GitHub repository per task file.
- `push` checks that GitHub has not changed since the merge base, but GitHub
  has no conditional writes for issues: a change made between the check and
  the write can be overwritten.
- Only tasks already linked are pushed; there is no way yet to publish a
  local task.
- Anonymous requests are limited to 60 an hour by GitHub.

## Keeping issue history in Git (proposal, t0071)

Recommendation (Codex): For projects such as `awt` and `abif`, keep the
editable `tasks.org` on an orphan branch named `tasks` in the same repository.
Check it out in a separate worktree. Use GitHub Issues for public collaboration
and commit snapshots of the synchronized file to preserve its history.

An [orphan branch](https://git-scm.com/docs/git-checkout) starts with a
commit that has no parent. Its history can begin with the first issue
snapshot, independently of the source history. A separate
[worktree](https://git-scm.com/docs/git-worktree) keeps both branches
checked out at once. This is what prevents a source checkout from replacing
the live task file.

For example, suppose issue #8 was open in an old release and has since
closed. If the release tracked the live file, checking it out could restore
`TODO`. Against a last sync of `DONE`, that looks like a request to reopen
the issue. With source in `~/src/awt` and the `tasks` branch in
`~/src/awt.tasks`, checking out the release leaves the task file alone.

Once that layout exists, run `ort` in the task worktree or use
`ort --file ~/src/awt.tasks/tasks.org status` from the source directory.
Use `ort pull` and `ort push` for issue changes. Review the file before
committing it. A Git push publishes the entire committed history, including
any local notes, to everyone with repository access. It does not update
GitHub Issues.

Recommendation (Codex): Start with one checkout editing the task file.
A second clone gets the committed snapshots but lacks the local merge bases
and pull cursor described under FILES. Restoring an old task snapshot can
also reintroduce stale values. The branch alone cannot distinguish those
values from intentional edits. See t0071 for recovery and discovery work.

### Counter-proposal: merge bases in the file

Recommendation (Claude): Store each issue's merge base in the task itself,
so that Git cannot separate a file from its bases. Then `tasks.org` can be
committed on the source branch. The orphan branch becomes optional tidiness
rather than a safety measure.

The hazard above exists because the base lives in
`$XDG_STATE_HOME/.../issues/<N>.json` while Git versions the file. `plan_pull`
merges each of the four fields separately: it compares local, base, and
remote values. Only equality matters, so a short hash for each field is
enough:

```org
** TODO t0012 Fix the parser crash
:PROPERTIES:
:GH_ISSUE: electorama/awt#8
:GH_BASE: title=3fa9c2 state=9b1e04 description=c07d11 labels=5a2f88
:END:
```

- A local edit is a field whose hash differs from `GH_BASE`, and a remote
  change is a GitHub value whose hash differs from it. Pull, push, and
  conflict rules are otherwise unchanged.
- If an old commit is checked out, its TODO comes with its old base. Ortask
  sees no local edit, and `ort pull` brings the task up to date. A fresh
  clone works without any state directory.
- Workflow: one checkout. `ort pull`, edit, `ort push`, then commit and
  `git push` as usual.

Costs and open points:

- One extra property line per synced task.
- Conflict reports lose the base *value*, because only its hash is kept.
  The state file could stay as a cache for that display.
- The batch cursor (`since`) is still per machine. After an old checkout, it
  would skip issues that GitHub has not changed since the last pull. Those
  tasks stay stale but are never pushed wrongly. A full pull, or a cursor
  that is ignored when the file's bases are older, would fix that.
- Migration: on the first sync, write `GH_BASE` from the existing JSON base.

### Assessment and layered recommendation

Recommendation (Gemini): Treat these two proposals as complementary rather
than mutually exclusive. They solve different problems:

- **Correctness (Claude's `GH_BASE`):** Keeping the merge base outside Git
  creates a split-brain failure whenever the file moves independently of
  `$XDG_STATE_HOME`. `plan_pull` and `push_payload` in `ortasklib/githubsync.py`
  only test equality on the four fields, so per-field hashes in `GH_BASE`
  eliminate stale-base reopens across checkouts, restores, and fresh clones.
- **Branch ergonomics (Codex's orphan branch + worktree):** Even with `GH_BASE`
  in the file, keeping `tasks.org` on the source branch swaps out the live file
  on old-release checkouts and mixes issue churn into source history. Keeping
  it on an orphan branch in a separate worktree remains a good optional layout
  for repositories like `awt` and `abif`.

Suggested order: implement `GH_BASE` first so any Git layout is safe, then
document the orphan branch + worktree as an optional layout.

Implementation details to carry into the `GH_BASE` spec:

- `--ours` conflict resolution keeps local field values but sets the base to
  GitHub's remote values (`plan_pull`) so the next `push` knows to send them.
  With `GH_BASE`, `ort pull --ours` must rewrite `GH_BASE` in the task file
  with the remote hashes.
- Hash the canonical normalized field values that `task.fields` and
  `remote_fields` already compare (such as sorted `labels`), not raw API
  strings.
- Keep the existing JSON base file only as an optional cache for showing base
  values in conflict diffs.
- Handle a stale per-machine `since` cursor (after checking out an older commit
  or cloning fresh) by ignoring it when bases don't match or adding `--full`.
- Privacy warning applies to both layouts: `git push` to a public remote
  publishes `*** Local notes` whether it lives on the source branch or an
  orphan branch.

## FOLLOW-UP WORK

- `t0071` — support Git history for synchronized task files in a separate worktree.

- `t0064` — `ort push --new ID` publishes a local task as a new issue, without
  creating a duplicate when a create's outcome is unknown.
- `t0065` — post local comments (those without `SOURCE_ID`) to the issue.
- Not filed: sub-issues and dependencies (`blocked_by` ↔ `BLOCKER`); Projects
  fields, assignees, milestones, and priorities. Each needs its own mapping,
  and Projects needs GitHub's GraphQL API.

## HISTORY

Specified and built under `t0060` (`t0060.1`–`t0060.5`), with native
attribution (`t0062`) and comments (`t0063`), in 2026. RobLa's decisions of
2026-12-11: the verbs live on `ort`; one repository per file; batch pull
discovers open issues; title, state, description, and labels sync both ways,
comments pull only; new issues only through `push --new`; conflicts are
refused and resolved with `--ours`/`--theirs`; push authenticates with a
token or `gh auth token`; the scope is the `#+ORTASK_GITHUB:` line;
`:GH_SYNC: no` excludes a task; a batch applies clean issues and skips
conflicts. The design document behind these decisions, with each model's
recommendations, is in this file's git history before this rewrite.
