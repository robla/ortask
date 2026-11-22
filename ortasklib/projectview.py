"""One-line project views shared by ``pmgr -i`` and ``pmgr report``.

The navigator's row, the highlighted project's summary line, and the workload
and age columns live here so the static report and the interactive navigator
cannot drift apart. Moved from ``projmgr.py`` for ``t0058``; ``projmgr.py``
keeps its old underscore names as aliases.
"""

from __future__ import annotations

import time

from . import manager


def project_note(project: manager.Project) -> str:
    """The trailing note for a project that cannot simply be opened."""
    if project.warning:
        return f"  ({project.warning})"
    if project.org_file is None:
        return "  (no task file)"
    return ""


def project_location(project: manager.Project) -> str:
    """Where a project is, plus whatever the user needs told about it."""
    real = manager.friendly_path(manager.real_project_path(project))
    return f"{real}{project_note(project)}"


def project_summary(
    project: manager.Project,
    metadata: manager.ProjectMetadata | None = None,
) -> str:
    """Where the highlighted project actually lives.

    A project menu must never make the reader guess at a location, so this
    names the directory and the task file for whichever row is highlighted.
    The task file is given by name when it sits directly in the project
    directory, and by path when it does not.
    """
    directory = manager.real_project_path(project)
    parts = [manager.friendly_path(directory)]
    org_file = manager.canonical_org_file(project)
    if org_file is not None:
        parts.append(
            org_file.name
            if org_file.parent == directory
            else manager.friendly_path(org_file)
        )
    elif project.warning:
        parts.append(project.warning)
    else:
        parts.append("(no task file)")
    if metadata is not None and metadata.warning:
        parts.append(f"metadata: {metadata.warning}")
    if metadata is not None:
        mismatch = project_task_file_mismatch(project, metadata)
        if mismatch:
            parts.append(mismatch)
    return "  ·  ".join(parts)


def read_snapshot(
    project: manager.Project,
    snapshots: dict[str, manager.ProjectSnapshot] | None,
) -> manager.ProjectSnapshot:
    """This render's reading of one project's task file."""
    if snapshots is not None and project.name in snapshots:
        return snapshots[project.name]
    return manager.read_project_snapshot(project)


def project_tasks(
    project: manager.Project,
    snapshot: manager.ProjectSnapshot | None = None,
) -> str:
    """How much open work a project has — the navigator's reason to exist.

    Counts the same top-level tasks ``projmgr.py list`` shows, so the number
    here and the rows there agree. The count comes from the render's snapshot
    rather than a fresh parse, so a row cannot disagree with the filter that
    kept it.
    """
    if project.warning:
        return f"({project.warning})"
    if manager.canonical_org_file(project) is None:
        return "(no task file)"
    reading = snapshot if snapshot is not None else manager.read_project_snapshot(project)
    if not reading.readable:
        return "(unreadable)"
    if not reading.total_tasks:
        return "(no tasks)"
    return f"{reading.open_tasks} open"


#: Shown when a project's task file cannot be read, so its age is unknowable.
UNKNOWN_AGE = "-"

#: Padding for the project name in the navigator and the cdproj picker, which
#: share it so a project sits in the same place in both. A longer name still
#: pushes the row right rather than being cut.
PROJECT_NAME_WIDTH = 14

_MINUTE = 60
_HOUR = 60 * _MINUTE
_DAY = 24 * _HOUR
_WEEK = 7 * _DAY
_YEAR = 365 * _DAY

#: Largest unit that still reads as a whole number, from the last change.
_AGE_UNITS = (
    (_MINUTE, 1, ""),
    (_HOUR, _MINUTE, "m"),
    (_DAY, _HOUR, "h"),
    (_WEEK, _DAY, "d"),
    (_YEAR, _WEEK, "w"),
)


def project_modified(
    snapshot: manager.ProjectSnapshot | None = None,
    *,
    now_ns: int | None = None,
) -> str:
    """How long since the task file changed — the Modified sort, made visible.

    Sorting by a key nobody can see is a guess, so this appears in every order
    rather than only in the one that uses it. Relative age rather than a
    timestamp: the question a reader has here is how stale a project is, not
    exactly when it was touched.
    """
    if snapshot is None or snapshot.modified_ns is None:
        return UNKNOWN_AGE
    now = time.time_ns() if now_ns is None else now_ns
    seconds = max((now - snapshot.modified_ns) // 1_000_000_000, 0)
    for limit, size, unit in _AGE_UNITS:
        if seconds < limit:
            return f"{seconds // size}{unit}" if unit else "now"
    return f"{seconds // _YEAR}y"


def project_priority(metadata: manager.ProjectMetadata) -> str:
    """Compact priority text for a navigator row; blank means deliberately unset."""
    return metadata.priority.upper() if metadata.priority else " "


def project_task_file_mismatch(
    project: manager.Project, metadata: manager.ProjectMetadata
) -> str | None:
    """Avoid deriving a second warning from an already-ambiguous mirror."""
    if metadata.warning and "TASK_FILE" in metadata.warning:
        return None
    return manager.task_file_mirror_mismatch(project, metadata.task_file)


def project_metadata_note(
    project: manager.Project, metadata: manager.ProjectMetadata
) -> str:
    notes: list[str] = []
    if metadata.warning:
        notes.append(f"metadata: {metadata.warning}")
    if project_task_file_mismatch(project, metadata):
        notes.append("TASK_FILE differs")
    return f"({' · '.join(notes)})" if notes else ""


def navigator_row(
    project: manager.Project,
    metadata: manager.ProjectMetadata,
    snapshot: manager.ProjectSnapshot | None = None,
    *,
    now_ns: int | None = None,
) -> str:
    """Priority, name, workload, age, and description for one interactive row."""
    # Joined rather than concatenated so an overflowing column — a broken
    # project's warning lands in the workload one — still cannot run into the
    # next field.
    prefix = "  ".join(
        (
            f"[{project_priority(metadata)}] {project.name:<{PROJECT_NAME_WIDTH}}",
            f"{project_tasks(project, snapshot):<12}",
            f"{project_modified(snapshot, now_ns=now_ns):<4}",
        )
    )
    suffix = "  ".join(
        part
        for part in (
            metadata.description or "",
            project_metadata_note(project, metadata),
        )
        if part
    )
    return f"{prefix}  {suffix}".rstrip()
