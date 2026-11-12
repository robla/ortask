"""Shared file policy for CLI and buffered task creation."""

from pathlib import Path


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

