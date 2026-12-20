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

**Proposed workflow for `awt` and `abif`** — Each project keeps one
repository. Track `tasks.org` alongside the source on the same branch.
Git versions the document. GitHub Issues remains the shared place to
discuss and update issues. Only ortask sync commands transfer changes
between the two in this workflow.

This proposal depends on portable merge bases. Today ortask stores them
outside the repository (see FILES). A checkout can replace the document
while leaving those bases behind.

### A typical session after implementation

1. Update your working branch as usual. Resolve any Git conflicts in
   `tasks.org`, checking each affected heading and its properties together.
2. Run `ort pull` to bring in changes from GitHub Issues. Review any
   conflicts before choosing which edits to keep.
3. Edit `tasks.org` with ortask or an editor.
4. Run `ort push --dry-run`. Check for unintended changes, especially
   reopened issues after a checkout or restore. Use `ort push ID` to
   publish one task or `ort push` to publish all reviewed changes.
5. Review `git diff -- tasks.org` and commit the file along with its
   updated sync metadata. Use `git push` to share the committed history.

**Privacy** — Review the entire file before its first commit. Ortask keeps
`*** Local notes` out of GitHub Issues, but anyone who can read the Git
history can read committed notes. Keep private material outside the tracked
file.

### How an old checkout would work

Suppose issue #8 was open in an old release and has since closed. Checking
out that release restores `TODO`. If the machine remembers the newer
`DONE` as the last synchronized state, the older heading looks like a
request to reopen the issue.

Claude proposed a `GH_BASE` property on each linked task. It records a hash
of each synchronized field's last agreed value. In the example, Git restores
both `TODO` and the hash of `TODO`. Ortask can tell that the heading still
matches its base and pull the closure from GitHub. A fresh clone has the
same information.

There is a limit. If the old commit included an unpublished edit, that edit
still differs from its base. Ortask cannot tell whether you still want it.
A Git merge can also combine a heading from one branch with metadata from
another. These are reasons to review the proposed issue changes in step 4.

### Implementation and verification

Gemini proposed implementing portable bases first and keeping branch layout
optional. The following checks cover that proposal and the checkout risks
above.

- Hash the normalized title, state, description and labels that ortask
  compares, including consistent label ordering. With `ort pull --ours`,
  retain the local edit and record the remote value's hash so the next
  push can detect the edit.
- Migrate existing JSON bases only when they apply to the file being
  migrated. If that is uncertain, surface the differences for review.
  Hashes cannot display the original text in a conflict report. A matching
  JSON cache could supply it when available.
- After a restore or branch switch, ignore the machine's last batch pull
  time (`since`) if it could skip changes the file has yet to receive.
  Test that a fresh clone and an old checkout both pick up issue #8's
  closure even if GitHub has seen no recent activity on that issue.
- Test a restored unpublished edit and a Git merge that changes the heading
  and base independently. Verify what the dry run proposes in each case.

### Optional separate worktree

Codex originally proposed an orphan `tasks` branch in the same repository.
Its first commit has no parent, so its history starts with the task file.
A separate worktree, such as `~/src/awt.tasks`, keeps that branch checked
out while `~/src/awt` switches releases. Run `ort` in the task worktree or
use `ort --file ~/src/awt.tasks/tasks.org status` from the source directory.
This layout keeps the live task file in place but still needs portable
bases when cloning or restoring task history.

### Revised recommendations

Should the same-branch workflow be the default for `awt` and `abif`?
Each model can replace its own placeholder or update its entry below.

**Recommendation (Claude)**

*Awaiting Claude's revised recommendation.*

**Recommendation (Codex)**

Try the same branch in one project after portable bases and automatic
recovery from stale batch timestamps pass the checks above. Use the
separate worktree if switching releases disrupts task work or issue updates
make source history harder to follow.

**Recommendation (Gemini)**

*Awaiting Gemini's revised recommendation.*

**RobLa's decision**

*Open.*

## FOLLOW-UP WORK

- `t0071` — track synchronized tasks in Git with portable merge bases and
  an optional separate worktree.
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
