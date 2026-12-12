"""Shared file policy for CLI and buffered task creation."""

import getpass
import os
import subprocess
from pathlib import Path

from .manager import read_ortask_option


BOOTSTRAP_TASK_FILE_NAMES = {"tasks.org", "task.org", "todo.org", "TODO.org"}


def is_dedicated_task_file(path: Path) -> bool:
    """True for filenames ortask may initialize as task files."""
    name = path.name
    return name in BOOTSTRAP_TASK_FILE_NAMES or name.endswith(".task.org")


def can_create_tasks_section(path: Path, text: str) -> bool:
    """Only bootstrap empty files that are clearly intended to be task files."""
    return not text.strip() and is_dedicated_task_file(path)


def archive_path(path: Path) -> Path:
    """Return the stock Org archive path beside the canonical source file."""
    source = path.expanduser().resolve()
    return source.with_name(source.name + "_archive")



def default_reporter() -> str | None:
    """``[user] name`` in ortask.ini, else ``git config user.name``, else the login."""
    name = read_ortask_option("user", "name")
    if name:
        return name
    try:
        result = subprocess.run(
            ["git", "config", "user.name"], capture_output=True, text=True, check=False
        )
        if result.stdout.strip():
            return result.stdout.strip()
    except OSError:
        pass
    try:
        return getpass.getuser() or None
    except (OSError, KeyError):
        return os.environ.get("USER") or None
