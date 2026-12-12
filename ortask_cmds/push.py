"""Push local changes to linked GitHub issues: one (t0060.3) or the file's scope (t0060.4)."""

from __future__ import annotations

import argparse
import sys

from ortasklib import core, githubbatch, githubsync, tasks, upstream_github
from ortasklib import log as eventlog


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("push", help="send local changes to linked GitHub issues")
    parser.add_argument("id", metavar="ID", nargs="?", help="one task (default: the file's scope)")
    parser.add_argument("--dry-run", action="store_true", help="show the changes without sending")
    parser.set_defaults(func=run_push)


def run_push(args: argparse.Namespace) -> int:
    if args.id is None:
        return _push_all(args)
    task_id = core.normalize_id(args.id)
    try:
        text = args.file.read_text(encoding="utf-8")
        task = githubsync.linked_task(text, task_id)
        base = githubsync.read_base(text, task.repository, task.number)
        if base is None:
            raise githubsync.SyncError(
                f"no merge base for {task.repository}#{task.number}; run 'ort pull {task.item.ref}' first"
            )
        issue = upstream_github.fetch_issue(task.repository, task.number)
        remote = githubsync.remote_fields(issue)
        changed = [name for name in githubsync.FIELDS if remote[name] != base.get(name)]
        if changed:
            raise githubsync.SyncError(
                f"{task.repository}#{task.number} changed on GitHub ({', '.join(changed)}); "
                f"run 'ort pull {task.item.ref}' first"
            )
        payload = githubsync.push_payload(task, base, issue)
    except (tasks.TaskNotFound, core.AmbiguousTask) as exc:
        print(f"push: task not found or ambiguous: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"push: {exc}", file=sys.stderr)
        return 1

    print(f"{task.item.ref} → {task.repository}#{task.number}")
    if not payload:
        print("  nothing to push")
        return 0
    for name in githubsync.FIELDS:
        if task.fields[name] != base.get(name):
            print(f"  {name}")
    if args.dry_run:
        return 0
    try:
        updated = upstream_github.update_issue(task.repository, task.number, payload)
    except ValueError as exc:
        print(f"push: {exc}", file=sys.stderr)
        return 1
    githubsync.write_base(task.repository, task.number, githubsync.remote_fields(updated))
    eventlog.record(
        eventlog.make_event(
            "ort", "push", task={"id": task.item.ref},
            detail={"issue": f"{task.repository}#{task.number}", "fields": sorted(payload)},
        ),
        source_file=args.file,
    )
    return 0


def _push_all(args: argparse.Namespace) -> int:
    try:
        text = args.file.read_text(encoding="utf-8")
        reports = githubbatch.push_all(text, args.dry_run)
    except (OSError, ValueError) as exc:
        print(f"push: {exc}", file=sys.stderr)
        return 1
    if not reports:
        print("nothing to push")
    for report in reports:
        fields = ", ".join(report.fields)
        if report.error:
            print(f"  {report.task} → #{report.number}: failed: {report.error}")
        else:
            print(f"  {report.task} → #{report.number}: {fields}")
    failed = [report for report in reports if report.error]
    if not args.dry_run:
        pushed = [report for report in reports if not report.error]
        if pushed:
            eventlog.record(
                eventlog.make_event(
                    "ort", "push",
                    detail={"tasks": [report.task for report in pushed]},
                ),
                source_file=args.file,
            )
    return 1 if failed else 0
