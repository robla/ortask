"""Create a task file from a GitHub repository's issues."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from ortasklib import core, githubsync, tasks, upstream_github
from ortasklib.taskcreation import archive_path


def register(subparsers) -> None:
    parser = subparsers.add_parser("import", help="create a task file from GitHub issues")
    parser.add_argument("repository", nargs="?", help="GitHub URL or owner/repo (default: Git remote)")
    parser.add_argument("--assignee", help="import only issues for this GitHub login")
    parser.add_argument("--dry-run", action="store_true", help="show the mapping without writing")
    parser.add_argument("--label", action="append", default=[], help="require a label (repeatable)")
    parser.add_argument("--state", choices=("all", "closed", "open"), default="all",
                        help="upstream issue state (default: all)")
    parser.set_defaults(func=run_import)


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def _discover_repository() -> str:
    remotes = _git("remote", "-v")
    names: set[str] = set()
    for line in remotes.stdout.splitlines():
        fields = line.split()
        if len(fields) != 3 or fields[2] != "(fetch)":
            continue
        name, url, _ = fields
        if not url.startswith(("https://", "http://", "ssh://", "git://", "git@github.com:")):
            continue
        try:
            repository = upstream_github.repository_name(url)
        except ValueError:
            continue
        if name == "origin":
            return repository
        names.add(repository)
    if len(names) == 1:
        return names.pop()
    if names:
        raise ValueError("multiple GitHub remotes found; specify owner/repo")
    raise ValueError("no GitHub remote found; specify owner/repo")


def _render(
    repository: str,
    issues: list[upstream_github.Issue],
    ids: dict[int, str],
    snapshot: str,
    comments: list[upstream_github.Comment],
    scope: githubsync.Scope,
) -> str:
    lines = [
        tasks.RECOMMENDED_DECLARATION,
        f"#+ORTASK_IMPORT_BASE: {snapshot}",
        githubsync.scope_line(scope),
        "",
        "* Tasks",
    ]
    for issue in sorted(issues, key=lambda issue: ids[issue.number]):
        notes = [comment for comment in comments if comment.issue_number == issue.number]
        lines.extend(githubsync.issue_task_lines(repository, issue, ids[issue.number], notes))
        lines.append("")
    return core.lines_to_text(lines)


def _write_new_file(path: Path, text: str) -> None:
    """Publish a complete file without replacing any existing entry."""
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False,
    ) as staged:
        temporary = Path(staged.name)
        try:
            staged.write(text)
            staged.close()
            os.link(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def run_import(args: argparse.Namespace) -> int:
    try:
        if args.interactive:
            raise ValueError("--interactive is not supported")
        repository = (
            upstream_github.repository_name(args.repository)
            if args.repository else _discover_repository()
        )
        destination = args.file or os.environ.get("ORTASK_FILE")
        if destination is None:
            root = _git("rev-parse", "--show-toplevel")
            destination = Path(root.stdout.rstrip("\n")) / "tasks.org" if root.returncode == 0 else "tasks.org"
        path = Path(destination).expanduser().absolute()
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"destination already exists: {path}")
        if not path.parent.is_dir():
            raise FileNotFoundError(f"destination directory does not exist: {path.parent}")
        archive = archive_path(path)
        archived = tasks.task_ids_in_headings(archive.read_text(encoding="utf-8")) if archive.exists() else set()
        started = githubsync.utc_now()
        issues = upstream_github.fetch_issues(
            repository, state=args.state, labels=args.label, assignee=args.assignee,
        )
        ids = githubsync.allocate_ids(issues, archived)
        comments = (
            [c for c in upstream_github.fetch_comments(repository) if c.issue_number in ids]
            if any(issue.comments for issue in issues) and not args.dry_run else []
        )
        print(f"{repository} → {path} ({len(issues)} issues)")
        for issue in issues:
            print(f"  #{issue.number} → {ids[issue.number]}  {githubsync.task_title(issue.title)}")
        if args.dry_run:
            return 0

        # The initial remote and merge base are identical. Name this immutable
        # snapshot by content so a failed publish can be retried safely.
        snapshot = json.dumps({
            "repository": repository,
            "scope": {"state": args.state, "labels": args.label, "assignee": args.assignee},
            "issues": [dict(asdict(issue), task_id=ids[issue.number]) for issue in issues],
            "comments": [asdict(comment) for comment in comments],
        }, indent=2) + "\n"
        digest = sha256(snapshot.encode()).hexdigest()
        state_home = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        snapshot_dir = state_home / "ortask" / "imports"
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        core.atomic_write(snapshot_dir / f"{digest}.json", snapshot)
        # Later batch pulls discover open issues unless the import chose a state.
        scope = githubsync.Scope(
            repository, args.state if args.state != "all" else "open",
            tuple(args.label), args.assignee,
        )
        _write_new_file(path, _render(repository, issues, ids, digest, comments, scope))
        githubsync.write_sync_state(path, repository, {"since": started, "pending": []})
    except (OSError, ValueError) as exc:
        print(f"import: {exc}", file=sys.stderr)
        return 1
    print(f"Created {path}")
    return 0
