"""``pmgr report``: every open task in every registered project (t0058).

The report model and layouts live in ``ortasklib.report``; this module owns
the options, the pager, and the exit status. See ``docs/report.md``.
"""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys

from ortasklib import manager, report

DEFAULT_PAGER = "less -FRX"


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "report",
        help="report every open task, high priority first, then by project",
        epilog="Run 'pmgr help report' for commands to explore the report.",
    )
    parser.add_argument(
        "--layout",
        choices=sorted(report.LAYOUTS),
        default=report.DEFAULT_LAYOUT,
        help=f"report layout (default: {report.DEFAULT_LAYOUT})",
    )
    parser.add_argument(
        "--no-pager",
        action="store_true",
        help="print to stdout even on a terminal",
    )
    parser.add_argument("--registry", default=argparse.SUPPRESS,
                        help="registry directory to report on")
    parser.set_defaults(func=run_report)


def _page(text: str) -> bool:
    """Show text through $PAGER or less; False if neither could be started."""
    candidates = [os.environ.get("PAGER"), DEFAULT_PAGER]
    for command in candidates:
        if not command:
            continue
        try:
            argv = shlex.split(command)
        except ValueError:
            continue
        if not argv:
            continue
        try:
            subprocess.run(argv, input=text, text=True, check=False)
        except OSError:
            continue
        return True
    return False


def run_report(args: argparse.Namespace) -> int:
    workspace, display_path = manager.resolve_registry(args.registry)
    if not workspace.is_dir():
        print(f"project directory not found: {workspace}", file=sys.stderr)
        return 1
    try:
        model = report.build_report(workspace, display_path)
    except OSError as exc:
        print(f"could not read registry {display_path}: {exc}", file=sys.stderr)
        return 1
    text = report.LAYOUTS[args.layout](model)
    if args.no_pager or not sys.stdout.isatty() or not _page(text):
        sys.stdout.write(text)
    return 0
