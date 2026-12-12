"""Sparse batch sync for a task file's GitHub scope (t0060.4).

Built on the single-issue merge in ``githubsync``: ``pull_all`` reads the
issues changed since the last batch pull and merges or creates tasks;
``push_all`` pushes each linked task's local changes; ``status`` is offline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import orglib

from . import core, githubsync, tasks, upstream_github


@dataclass
class IssueReport:
    number: int
    task: str
    lines: list[str] = field(default_factory=list)


@dataclass
class PullResult:
    scope: githubsync.Scope
    text: str
    applied: list[IssueReport] = field(default_factory=list)
    created: list[IssueReport] = field(default_factory=list)
    conflicts: list[IssueReport] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    bases: dict[int, dict] = field(default_factory=dict)
    remotes: dict[int, tuple[dict | None, dict]] = field(default_factory=dict)
    started: str = ""
    pending: list[int] = field(default_factory=list)


def scope_of(text: str) -> githubsync.Scope:
    scope = githubsync.parse_scope(text)
    if scope is None:
        raise githubsync.SyncError(
            "no #+ORTASK_GITHUB: scope in this file; add one, or name a task ID"
        )
    return scope


def _links(text: str, repository: str) -> tuple[dict[int, githubsync.LinkedTask], list[str]]:
    by_number: dict[int, githubsync.LinkedTask] = {}
    duplicates: set[int] = set()
    notices = []
    for task in githubsync.linked_tasks(text):
        if task.repository != repository:
            notices.append(f"{task.item.ref}: links {task.repository}, outside this file's scope")
            continue
        if task.number in by_number:
            duplicates.add(task.number)
        by_number[task.number] = task
    for number in sorted(duplicates):
        notices.append(f"#{number} is linked from more than one task; skipped")
        del by_number[number]
    return by_number, notices


def pull_all(path: Path, text: str, archive_text: str, resolve: str | None) -> PullResult:
    """Plan and apply, in memory, a batch pull. Nothing is written here."""
    scope = scope_of(text)
    repository = scope.repository
    sync = githubsync.read_sync_state(path, repository)
    result = PullResult(scope, text, started=githubsync.utc_now())
    issues = {
        issue.number: issue
        for issue in upstream_github.fetch_issues(repository, state="all", since=sync.get("since"))
    }
    for number in sync.get("pending", []):
        if number not in issues:
            issues[number] = upstream_github.fetch_issue(repository, number)

    links, result.notices = _links(text, repository)
    archived = {task.number: task.item.ref for task in githubsync.linked_tasks(archive_text)}
    new_issues = []
    for number in sorted(issues):
        issue = issues[number]
        if number in links:
            task = githubsync.linked_task(result.text, links[number].item.ref)
            if githubsync.excluded(task):
                continue
            base = githubsync.read_base(result.text, repository, number)
            notes = (
                upstream_github.fetch_issue_comments(repository, number)
                if issue.comments > len(task.comment_ids) else []
            )
            plan = githubsync.plan_pull(task, base, issue, notes, resolve)
            report = IssueReport(number, task.item.ref)
            if plan.conflicts:
                report.lines = [
                    f"conflict in {change.name}: base {githubsync.describe(change.base)}, "
                    f"local {githubsync.describe(change.local)}, "
                    f"remote {githubsync.describe(change.remote)}"
                    for change in plan.conflicts
                ]
                result.conflicts.append(report)
                result.remotes[number] = (base, plan.remote)
                result.pending.append(number)
                continue
            result.text = githubsync.apply_pull(result.text, plan)
            result.bases[number] = plan.new_base
            report.lines = [f"{change.name} updated" for change in plan.apply]
            report.lines += [f"new comment by {note.author}" for note in plan.new_comments]
            report.lines += [f"{change.name}: local change pending push" for change in plan.pending]
            if report.lines:
                result.applied.append(report)
        elif number in archived:
            result.notices.append(
                f"#{number} changed on GitHub; its task {archived[number]} is archived"
            )
        elif githubsync.in_scope(issue, scope):
            new_issues.append(issue)

    if new_issues:
        reserved = {item.id for item in orglib.parse(result.text).tasks() if item.id}
        reserved |= tasks.task_ids_in_headings(archive_text)
        ids = githubsync.allocate_ids(new_issues, reserved)
        block: list[str] = []
        for issue in new_issues:
            notes = (
                upstream_github.fetch_issue_comments(repository, issue.number)
                if issue.comments else []
            )
            block += githubsync.issue_task_lines(repository, issue, ids[issue.number], notes)
            result.bases[issue.number] = githubsync.remote_fields(issue)
            result.created.append(IssueReport(
                issue.number, ids[issue.number], [githubsync.task_title(issue.title)]
            ))
        result.text = _append_tasks(result.text, block)
    return result


def _append_tasks(text: str, block: list[str]) -> str:
    """Insert task lines at the end of ``* Tasks``, creating it when absent."""
    lines = text.splitlines()
    start, end = core.find_tasks_range(lines)
    if start < 0:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("* Tasks")
        insert_at = len(lines)
    else:
        insert_at = end
        while insert_at > start + 1 and not lines[insert_at - 1].strip():
            insert_at -= 1
    lines[insert_at:insert_at] = block
    return core.lines_to_text(lines)


def commit_pull(path: Path, original: str, result: PullResult) -> None:
    """Write the task file, the merge bases, and the batch cursor."""
    if result.text != original:
        core.atomic_write(path, result.text)
    repository = result.scope.repository
    for number, fields in result.bases.items():
        githubsync.write_base(repository, number, fields)
    for number, (base, remote) in result.remotes.items():
        githubsync.write_base(repository, number, base, remote)
    githubsync.write_sync_state(
        path, repository, {"since": result.started, "pending": result.pending},
    )


@dataclass
class PushReport:
    task: str
    number: int
    fields: list[str]
    error: str = ""


def push_all(text: str, dry_run: bool) -> list[PushReport]:
    """Push every linked, included task's local changes, one issue at a time."""
    repository = scope_of(text).repository
    links, _ = _links(text, repository)
    reports = []
    for number, task in sorted(links.items()):
        if githubsync.excluded(task):
            continue
        base = githubsync.read_base(text, repository, number)
        if base is None:
            reports.append(PushReport(task.item.ref, number, [], "no merge base; pull it first"))
            continue
        fields = [name for name in githubsync.FIELDS if task.fields[name] != base.get(name)]
        if not fields:
            continue
        report = PushReport(task.item.ref, number, fields)
        reports.append(report)
        try:
            issue = upstream_github.fetch_issue(repository, number)
            remote = githubsync.remote_fields(issue)
            moved = [name for name in githubsync.FIELDS if remote[name] != base.get(name)]
            if moved:
                report.error = f"changed on GitHub ({', '.join(moved)}); pull first"
                continue
            if dry_run:
                continue
            payload = githubsync.push_payload(task, base, issue)
            updated = upstream_github.update_issue(repository, number, payload)
        except ValueError as exc:
            report.error = str(exc)
            continue
        # Recorded per issue, so a rerun after a partial failure resumes.
        githubsync.write_base(repository, number, githubsync.remote_fields(updated))
    return reports


@dataclass
class StatusLine:
    task: str
    number: int
    status: str
    fields: list[str] = field(default_factory=list)


def status(path: Path, text: str) -> tuple[githubsync.Scope, dict, list[StatusLine]]:
    """Each linked task's sync status from local files only."""
    scope = scope_of(text)
    repository = scope.repository
    links, _ = _links(text, repository)
    rows = []
    for number, task in sorted(links.items()):
        if githubsync.excluded(task):
            rows.append(StatusLine(task.item.ref, number, "excluded"))
            continue
        base = githubsync.read_base(text, repository, number)
        if base is None:
            rows.append(StatusLine(task.item.ref, number, "no base"))
            continue
        remote = githubsync.read_remote(repository, number) or base
        ahead = [name for name in githubsync.FIELDS if task.fields[name] != base.get(name)]
        behind = [name for name in githubsync.FIELDS if remote.get(name) != base.get(name)]
        both = [name for name in ahead if name in behind and task.fields[name] != remote.get(name)]
        if both:
            rows.append(StatusLine(task.item.ref, number, "conflict", both))
        elif ahead and behind:
            rows.append(StatusLine(task.item.ref, number, "ahead, behind", sorted({*ahead, *behind})))
        elif ahead:
            rows.append(StatusLine(task.item.ref, number, "ahead", ahead))
        elif behind:
            rows.append(StatusLine(task.item.ref, number, "behind", behind))
        else:
            rows.append(StatusLine(task.item.ref, number, "up to date"))
    return scope, githubsync.read_sync_state(path, repository), rows
