"""Pull one linked GitHub issue into its task (t0060.3)."""

from __future__ import annotations

import argparse
import sys

from ortasklib import core, githubsync, tasks, upstream_github
from ortasklib import log as eventlog


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("pull", help="merge a linked GitHub issue into its task")
    parser.add_argument("id", metavar="ID")
    parser.add_argument("--dry-run", action="store_true", help="show the plan without writing")
    resolve = parser.add_mutually_exclusive_group()
    resolve.add_argument("--ours", dest="resolve", action="store_const", const="ours",
                         help="resolve conflicts by keeping the local value")
    resolve.add_argument("--theirs", dest="resolve", action="store_const", const="theirs",
                         help="resolve conflicts by taking the GitHub value")
    parser.set_defaults(func=run_pull, resolve=None)


def show(value) -> str:
    """A short, one-line rendering of a field value."""
    if isinstance(value, list):
        return ", ".join(value) or "(none)"
    if value is None:
        return "(unknown)"
    lines = str(value).split("\n")
    first = repr(lines[0])
    return first + (f" (+{len(lines) - 1} lines)" if len(lines) > 1 else "")


def run_pull(args: argparse.Namespace) -> int:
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
