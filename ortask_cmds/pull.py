"""Pull linked GitHub issues into their tasks: one (t0060.3) or the file's scope (t0060.4)."""

from __future__ import annotations

import argparse
import sys

from ortasklib import core, githubbatch, githubsync, tasks, upstream_github
from ortasklib.taskcreation import archive_path
from ortasklib import log as eventlog


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("pull", help="merge linked GitHub issues into their tasks")
    parser.add_argument("id", metavar="ID", nargs="?", help="one task (default: the file's scope)")
    parser.add_argument("--dry-run", action="store_true", help="show the plan without writing")
    resolve = parser.add_mutually_exclusive_group()
    resolve.add_argument("--ours", dest="resolve", action="store_const", const="ours",
                         help="resolve conflicts by keeping the local value")
    resolve.add_argument("--theirs", dest="resolve", action="store_const", const="theirs",
                         help="resolve conflicts by taking the GitHub value")
    parser.set_defaults(func=run_pull, resolve=None)


show = githubsync.describe


def run_pull(args: argparse.Namespace) -> int:
    if args.id is None:
        return _pull_all(args)
    task_id = core.normalize_id(args.id)
    try:
        text = args.file.read_text(encoding="utf-8")
        task = githubsync.linked_task(text, task_id)
        base = githubsync.read_base(text, task.repository, task.number)
        issue = upstream_github.fetch_issue(task.repository, task.number)
        notes = (
            upstream_github.fetch_issue_comments(task.repository, task.number)
            if issue.comments else []
        )
        plan = githubsync.plan_pull(task, base, issue, notes, args.resolve)
    except (tasks.TaskNotFound, core.AmbiguousTask) as exc:
        print(f"pull: task not found or ambiguous: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"pull: {exc}", file=sys.stderr)
        return 1

    print(f"{task.item.ref} ← {task.repository}#{task.number}")
    for change in plan.apply:
        print(f"  {change.name}: {show(change.local)} → {show(change.remote)}")
    for note in plan.new_comments:
        print(f"  new comment by {note.author}")
    for change in plan.pending:
        print(f"  {change.name}: local change pending push")
    for change in plan.conflicts:
        print(f"  conflict in {change.name}:")
        print(f"    base:   {show(change.base)}")
        print(f"    local:  {show(change.local)}")
        print(f"    remote: {show(change.remote)}")
    if plan.conflicts:
        if not args.dry_run:
            # Remember GitHub's values for "ort status"; the base itself stays.
            githubsync.write_base(task.repository, task.number, base, plan.remote)
        print("Nothing written. Resolve with --ours or --theirs.", file=sys.stderr)
        return 2
    if not (plan.apply or plan.new_comments):
        print("  up to date")
    if args.dry_run:
        return 0

    updated = githubsync.apply_pull(text, plan)
    if updated != text:
        core.atomic_write(args.file, updated)
    githubsync.write_base(task.repository, task.number, plan.new_base)
    eventlog.record(
        eventlog.make_event(
            "ort", "pull", task={"id": task.item.ref},
            detail={"issue": f"{task.repository}#{task.number}",
                    "fields": [change.name for change in plan.apply],
                    "comments": len(plan.new_comments)},
        ),
        source_file=args.file,
    )
    return 0


def _pull_all(args: argparse.Namespace) -> int:
    try:
        text = args.file.read_text(encoding="utf-8")
        archive = archive_path(args.file)
        archive_text = archive.read_text(encoding="utf-8") if archive.exists() else ""
        result = githubbatch.pull_all(args.file, text, archive_text, args.resolve)
    except (OSError, ValueError) as exc:
        print(f"pull: {exc}", file=sys.stderr)
        return 1
    print(f"{args.file} ← {result.scope.repository}")
    for report in result.created:
        print(f"  #{report.number} → new {report.task}  {report.lines[0]}")
    for report in result.applied:
        for line in report.lines:
            print(f"  #{report.number} {report.task}: {line}")
    for report in result.conflicts:
        for line in report.lines:
            print(f"  #{report.number} {report.task}: {line}")
    for notice in result.notices:
        print(f"  {notice}")
    if not (result.created or result.applied or result.conflicts):
        print("  up to date")
    if args.dry_run:
        return 2 if result.conflicts else 0
    githubbatch.commit_pull(args.file, text, result)
    eventlog.record(
        eventlog.make_event(
            "ort", "pull",
            detail={"repository": result.scope.repository,
                    "updated": [report.task for report in result.applied],
                    "created": [report.task for report in result.created],
                    "conflicts": [report.task for report in result.conflicts]},
        ),
        source_file=args.file,
    )
    if result.conflicts:
        print("Conflicting issues were skipped; resolve with 'ort pull ID --ours' or '--theirs'.",
              file=sys.stderr)
        return 2
    return 0
