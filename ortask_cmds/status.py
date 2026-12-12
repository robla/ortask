"""Offline GitHub sync status for a task file's scope (t0060.4)."""

from __future__ import annotations

import argparse
import sys

from ortasklib import githubbatch


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("status", help="show GitHub sync status without network access")
    parser.set_defaults(func=run_status)


def run_status(args: argparse.Namespace) -> int:
    try:
        text = args.file.read_text(encoding="utf-8")
        scope, sync, rows = githubbatch.status(args.file, text)
    except (OSError, ValueError) as exc:
        print(f"status: {exc}", file=sys.stderr)
        return 1
    filters = [f"state={scope.state}", *(f"label={label}" for label in scope.labels)]
    if scope.assignee:
        filters.append(f"assignee={scope.assignee}")
    print(f"{scope.repository} ({' '.join(filters)}); last pull: {sync.get('since') or 'never'}")
    for row in rows:
        fields = f" ({', '.join(row.fields)})" if row.fields else ""
        print(f"  {row.task:<8} #{row.number:<6} {row.status}{fields}")
    return 0
