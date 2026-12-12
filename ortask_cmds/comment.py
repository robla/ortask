"""Add an attributed comment to a task (t0063)."""

from __future__ import annotations

import argparse
import sys

from ortasklib import comments, core, tasks
from ortasklib import log as eventlog
from ortasklib.taskcreation import default_reporter


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("comment", help="add a comment to a task")
    parser.add_argument("id", metavar="ID")
    parser.add_argument("text", metavar="TEXT")
    parser.set_defaults(func=run_comment)


def run_comment(args: argparse.Namespace) -> int:
    task_id = core.normalize_id(args.id)
    author = default_reporter()
    if not author:
        print("comment: no author name; set [user] name in ortask.ini", file=sys.stderr)
        return 1
    try:
        text = args.file.read_text(encoding="utf-8")
        lines = comments.add_comment(text, task_id, args.text, author)
    except tasks.TaskNotFound:
        print(f"task not found: {task_id}", file=sys.stderr)
        return 1
    except core.AmbiguousTask as exc:
        print(f"ambiguous task ID: {exc}; address it by line or run 'ort repair'",
              file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"comment: {exc}", file=sys.stderr)
        return 1
    core.write_lines(args.file, lines)
    eventlog.record(
        eventlog.make_event("ort", "comment", task={"id": task_id}),
        source_file=args.file,
    )
    print(f"commented on {task_id} in {args.file}")
    return 0
