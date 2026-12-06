"""General project-manager help and short workflow guides."""

import argparse
import shlex


def register(subparsers, root: argparse.ArgumentParser) -> None:
    parser = subparsers.add_parser("help", help="show general help or a topic")
    parser.add_argument("topic", nargs="?", choices=["report"])
    parser.add_argument("--registry", default=argparse.SUPPRESS,
                        help="registry directory to use in example commands")
    parser.set_defaults(root_parser=root)


def run_help(args: argparse.Namespace) -> int:
    if args.topic is None:
        args.root_parser.print_help()
        return 0

    command = "pmgr"
    if args.registry is not None:
        command += f" --registry {shlex.quote(args.registry)}"
    report = f"{command} report"
    navigator = f"{command} -i"
    general = "pmgr --help"
    width = max(len(report), len(navigator), len(general)) + 2
    print("Explore the report")
    print(f"  {report:<{width}}Show every open task, grouped by project")
    print(f"  {navigator:<{width}}Browse projects and their tasks interactively")
    print(f"  {general:<{width}}See all project commands")
    return 0
