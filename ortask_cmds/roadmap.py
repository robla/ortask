"""The read-only single-file roadmap command."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import sys

from ortasklib import core, dependencies


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("roadmap", help="show a work order for a goal")
    parser.add_argument("goals", metavar="ID", nargs="*", help="goal IDs (default: open :goal: tasks)")
    parser.add_argument("--all", action="store_true", help="include finished prerequisites")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--format", choices=("plain", "json"), default="plain")
    formats.add_argument("--json", action="store_const", const="json", dest="format")
    parser.set_defaults(func=run_roadmap)


def run_roadmap(args: argparse.Namespace) -> int:
    try:
        text = args.file.read_text(encoding="utf-8")
        report = dependencies.trace_roadmap(text, tuple(args.goals), include_done=args.all)
    except (OSError, ValueError, core.AmbiguousTask) as exc:
        print(f"roadmap: {exc}", file=sys.stderr)
        return 1

    if args.format == "json":
        print(json.dumps({"complete": report.complete, **asdict(report)}, indent=2))
    else:
        print(report.summary)
        for i, step in enumerate(report.steps, start=1):
            print(f"{i:>2}. {step.state or '?'} {step.description()}")
        for warning in report.warnings:
            print(f"Warning: {warning}")
        if report.not_on_roadmap is not None:
            print(f"{report.not_on_roadmap} open task(s) not on the roadmap")
    return 0 if report.complete else 2
