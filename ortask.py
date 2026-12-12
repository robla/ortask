#!/usr/bin/env python3
"""ortask — query and edit TODO tasks in org-mode files.

Operates on the ``* Tasks`` subtree when present, otherwise on valid task
headings across the org file, using standard TODO/DONE keywords and stable task
IDs (t0001, tw26W24, etc.).

This script is a thin CLI front-end: argument parsing, dispatch, and turning
``ortasklib`` results into human-readable output and exit codes. The parsing,
ID, and edit logic lives in ``ortasklib.core`` and ``ortasklib.tasks``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

# Make ``ortasklib`` importable regardless of the working directory.
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import orglib
from ortask_cmds import comment, import_issues, pull, push, roadmap, status
from ortasklib import core
from ortasklib.taskcreation import (
    BOOTSTRAP_TASK_FILE_NAMES,
    archive_path as _archive_path,
    can_create_tasks_section as _can_create_tasks_section,
    default_reporter,
    is_dedicated_task_file as _is_dedicated_task_file,
)
from ortasklib import log as eventlog
from ortasklib import conversation, dependencies, identifiers, manager, tasks
from ortasklib.core import (  # noqa: F401 — re-exported for tooling/tests
    TASKS_HEADING_RE,
    OrgFileDiscoveryError,
    TodoItem,
    atomic_write_pair,
    build_org_heading as _build_org_heading,
    canonical_id,
    filter_items,
    find_by_id,
    find_tasks_range as _find_tasks_range,
    normalize_id,
    parse_org,
    resolve_org_file,
    write_lines as _write_lines,
)
from ortasklib.tasks import (  # noqa: F401 — re-exported for tooling/tests
    find_repair_problems as _find_repair_problems,
    format_json,
    format_org,
    format_plain,
)


__version__ = "0.010"

DEFAULT_NEW_TASK_FILE = "tasks.org"


def _report_ambiguous(exc: core.AmbiguousTask) -> int:
    """Refuse an ambiguous selector, naming the headings that match it."""
    print(f"ambiguous task ID: {exc}", file=sys.stderr)
    print(
        "  address one of them by line (for example "
        f"{core.line_ref(exc.matches[0].line_num)}), or run 'ort repair'",
        file=sys.stderr,
    )
    return 1


def _task_at_line(lines: list[str], line_num: int) -> TodoItem | None:
    """The task heading on ``line_num`` of edited text, for logging."""
    return next(
        (item for item in parse_org(core.lines_to_text(lines)) if item.line_num == line_num),
        None,
    )


# ---------------------------------------------------------------------------
# Subcommand: list
# ---------------------------------------------------------------------------

def cmd_list(args: argparse.Namespace) -> int:
    try:
        text = args.file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        print(f"cannot read {args.file}: {exc}", file=sys.stderr)
        return 1
    all_items = parse_org(text)

    items = filter_items(all_items, state=args.state, root_only=args.root_only,
                         max_items=args.items)
    if args.format == "json":
        print(format_json(items))
        return 0

    if not all_items:
        print(f"no tasks found in {args.file}", file=sys.stderr)
        return 1

    if not items:
        print(f"no matching tasks", file=sys.stderr)
        return 0

    if args.format == "plain":
        out = format_plain(items)
    elif args.format == "org":
        out = format_org(items)
    else:
        print(f"unknown format: {args.format}", file=sys.stderr)
        return 1
    print(out)
    return 0


# ---------------------------------------------------------------------------
# Subcommand: show
# ---------------------------------------------------------------------------

def cmd_show(args: argparse.Namespace) -> int:
    args.id = normalize_id(args.id)
    text = args.file.read_text(encoding="utf-8")
    try:
        if getattr(args, "org", False):
            for line in tasks.show_lines(text, args.id):
                print(line)
            return 0
        # Wrap for a terminal; a pipe gets whole lines for less and grep.
        width = shutil.get_terminal_size().columns if sys.stdout.isatty() else 10**6
        lines = conversation.show_lines(text, args.id, width)
    except tasks.TaskNotFound:
        print(f"task not found: {args.id}", file=sys.stderr)
        return 1
    except core.AmbiguousTask as exc:
        return _report_ambiguous(exc)
    while lines and not lines[-1]:
        lines.pop()
    for line in lines:
        print(line)
    for line in dependencies.show_dependency_lines(text, args.id):
        print(line)
    return 0


# ---------------------------------------------------------------------------
# Subcommand: add
# ---------------------------------------------------------------------------

def cmd_add(args: argparse.Namespace) -> int:
    text = args.file.read_text(encoding="utf-8")
    archive_path = _archive_path(args.file)
    archive_text = (
        archive_path.read_text(encoding="utf-8")
        if archive_path.exists()
        else ""
    )
    try:
        new_lines, new_id = tasks.add_task(
            text,
            args.title,
            args.parent,
            allow_create_section=_can_create_tasks_section(args.file, text),
            reserved_ids=tasks.task_ids_in_headings(archive_text),
            reporter=default_reporter(),
        )
    except tasks.MissingTasksSection:
        print(
            f"no '* Tasks' section found in {args.file}; add one explicitly "
            "before using 'ortask.py add'",
            file=sys.stderr,
        )
        return 1
    except tasks.TaskNotFound as exc:
        print(f"parent task not found: {exc}", file=sys.stderr)
        return 1
    except core.AmbiguousTask as exc:
        return _report_ambiguous(exc)
    _write_lines(args.file, new_lines)
    eventlog.record(
        eventlog.make_event(
            "ort",
            "add",
            task={"id": new_id, "title": args.title},
            detail={"parent": new_id.rsplit(".", 1)[0]} if args.parent else None,
        ),
        source_file=args.file,
    )
    print(f"added {new_id} \"{args.title}\" to {args.file}")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: init
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    path = args.file.expanduser()
    if not _is_dedicated_task_file(path):
        print(
            f"init: not a dedicated task-file name: {path.name}",
            file=sys.stderr,
        )
        return 1
    if not path.parent.is_dir():
        print(f"init: parent directory not found: {path.parent}", file=sys.stderr)
        return 1

    if path.exists():
        if not path.is_file():
            print(f"init: not a file: {path}", file=sys.stderr)
            return 1
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(f"init: cannot read {path}: {exc}", file=sys.stderr)
            return 1
        if text.strip():
            print(f"init: refusing to overwrite nonempty file: {path}", file=sys.stderr)
            return 1
        try:
            _write_lines(path, [tasks.RECOMMENDED_DECLARATION, "* Tasks"])
        except OSError as exc:
            print(f"init: cannot write {path}: {exc}", file=sys.stderr)
            return 1
    else:
        created = False
        try:
            # Exclusive creation preserves the refusal-to-overwrite contract if
            # another process creates the path after the existence check.
            with path.open("x", encoding="utf-8") as handle:
                created = True
                handle.write(f"{tasks.RECOMMENDED_DECLARATION}\n* Tasks\n")
        except FileExistsError:
            print(
                f"init: refusing to overwrite existing file: {path}",
                file=sys.stderr,
            )
            return 1
        except OSError as exc:
            if created:
                path.unlink(missing_ok=True)
            print(f"init: cannot create {path}: {exc}", file=sys.stderr)
            return 1

    eventlog.record(
        eventlog.make_event("ort", "init", detail={"created": True}),
        source_file=path,
    )
    print(f"initialized {path}")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: archive
# ---------------------------------------------------------------------------

def cmd_archive(args: argparse.Namespace) -> int:
    source_path = args.file.expanduser().resolve()
    archive_path = _archive_path(args.file)
    try:
        source_text = source_path.read_text(encoding="utf-8")
        archive_text = (
            archive_path.read_text(encoding="utf-8")
            if archive_path.exists()
            else ""
        )
        source_items = {
            core.display_id(item): item for item in parse_org(source_text)
        }
        result = tasks.archive_tasks(
            source_text,
            archive_text,
            source_file=str(source_path),
            task_id=args.id,
        )
        if not result.task_ids:
            print(f"no DONE tasks to archive in {source_path}")
            return 0
        atomic_write_pair(
            archive_path,
            result.archive_text,
            source_path,
            result.source_text,
        )
    except tasks.TaskNotFound as exc:
        print(f"task not found: {exc}", file=sys.stderr)
        return 1
    except core.AmbiguousTask as exc:
        return _report_ambiguous(exc)
    except tasks.ArchiveError as exc:
        print(f"archive: {exc}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError) as exc:
        print(f"archive: {exc}", file=sys.stderr)
        return 1

    session = eventlog.new_session()
    events = []
    for task_id in result.task_ids:
        item = source_items.get(task_id)
        events.append(
            eventlog.make_event(
                "ort",
                "archive",
                session=session,
                task={"id": item.id if item else task_id, "title": item.text if item else ""},
                detail={"archive": manager.friendly_path(archive_path)},
            )
        )
    eventlog.record_many(events, source_file=source_path)

    noun = "subtree" if len(result.task_ids) == 1 else "subtrees"
    print(
        f"archived {len(result.task_ids)} {noun} "
        f"({', '.join(result.task_ids)}) to {archive_path}"
    )
    return 0


# ---------------------------------------------------------------------------
# Subcommands: done / open
# ---------------------------------------------------------------------------

def _ask_choice(question: str, choices: set[str]) -> str:
    """Read one letter from ``choices``; empty, EOF, or Ctrl-C cancel."""
    while True:
        try:
            answer = input(question).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return "c"
        if not answer:
            return "c"
        if answer in choices:
            return answer
        print(f"choose one of: {', '.join(sorted(choices))}")


def _resolve_completion(
    args: argparse.Namespace, text: str, ref: str, target: str,
) -> tuple[str, list[str]] | int:
    """Apply t0056.4's completion policy: revised text and removed IDs, or an exit code.

    Never leaves a terminal task with a blocker Org would enforce: completing
    a blocked task means removing its unmet blockers. Abandoned (MOOT)
    prerequisites satisfy Org, so they only warn without a terminal.
    """
    check = dependencies.completion_check(text, ref, target)
    for line in check.lines():
        print(line, file=sys.stderr)
    if not check.needs_decision:
        return text, []
    if check.problems:
        print(f"done: {ref} not changed", file=sys.stderr)
        return 2
    force = getattr(args, "remove_blockers", False)
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    removed: list[str] = []
    if check.unmet:
        if force:
            removed.extend(link.org_id for link in check.unmet)
        elif interactive:
            answer = _ask_choice(
                f"[r] remove those dependencies and mark {target}, [c] cancel: ",
                {"r", "c"},
            )
            if answer != "r":
                print("cancelled")
                return 1
            removed.extend(link.org_id for link in check.unmet)
        else:
            print(
                f"done: {ref} not changed; use --remove-blockers to remove its "
                "unmet dependencies and complete it",
                file=sys.stderr,
            )
            return 2
    if check.abandoned and interactive and not force:
        answer = _ask_choice(
            "[r] remove the abandoned dependencies, [k] keep them, [c] cancel: ",
            {"r", "k", "c"},
        )
        if answer == "c":
            print("cancelled")
            return 1
        if answer == "r":
            removed.extend(link.org_id for link in check.abandoned)
    if removed:
        text = dependencies.remove_completion_blockers(text, ref, removed)
    return text, removed


def _change_state(args: argparse.Namespace, target: str) -> int:
    args.id = normalize_id(args.id)
    text = args.file.read_text(encoding="utf-8")
    removed: list[str] = []
    try:
        item = tasks.resolve_task(parse_org(text), args.id)
        if target == "DONE":
            resolved = _resolve_completion(args, text, item.ref, target)
            if isinstance(resolved, int):
                return resolved
            text, removed = resolved
        new_lines = tasks.change_state(text, item.ref, target)
    except tasks.TaskNotFound:
        print(f"task not found: {args.id}", file=sys.stderr)
        return 1
    except core.AmbiguousTask as exc:
        return _report_ambiguous(exc)
    if removed:
        print(f"removed {', '.join(removed)} from {item.ref}'s BLOCKER")
    if new_lines is not None:
        _write_lines(args.file, new_lines)
        edited = _task_at_line(new_lines, item.line_num)
        if item.id is None and edited is not None:
            print(f"assigned {edited.id} to line {item.line_num + 1}")
        eventlog.record(
            eventlog.make_event(
                "ort",
                "done" if target == "DONE" else "open",
                task={
                    "id": edited.id if edited else item.id,
                    "title": item.text if item else "",
                    "from": item.state if item else None,
                    "to": target,
                },
                detail={"removed_blockers": removed} if removed else None,
            ),
            source_file=args.file,
        )
    return 0


def cmd_done(args: argparse.Namespace) -> int:
    return _change_state(args, "DONE")


# ---------------------------------------------------------------------------
# Subcommand: info
# ---------------------------------------------------------------------------

def cmd_info(args: argparse.Namespace) -> int:
    try:
        text = args.file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"cannot read task file {args.file}: {exc}", file=sys.stderr)
        return 1

    lines = text.splitlines()
    start, end = orglib.syntax.find_tasks_range(lines)
    depth = None
    start_line = None
    end_line = None
    if start != -1:
        m = re.match(r"^(\*+)", lines[start])
        depth = len(m.group(1)) if m else 1
        start_line = start + 1
        end_line = end
        tasks_desc = f"depth {depth}, lines {start_line}–{end_line}"
    else:
        tasks_desc = "none (entire file parsed)"

    items = orglib.parse(text).tasks()
    todo_count = sum(1 for t in items if t.state == "TODO")
    done_count = sum(1 for t in items if t.state == "DONE")
    moot_count = sum(1 for t in items if t.state == "MOOT")
    other_count = sum(1 for t in items if t.state not in {"TODO", "DONE", "MOOT"})
    total_count = len(items)

    numeric_items = [t for t in items if t.id and core.NUMERIC_ID_RE.match(t.id)]
    highest_numeric = None
    if numeric_items:
        max_num = max(int(t.id[1:].split(".")[0]) for t in numeric_items)
        highest_numeric = f"t{max_num:04d}"

    weekly_items = [t for t in items if t.id and core.WEEK_ID_RE.match(t.id)]
    highest_weekly = None
    if weekly_items:
        highest_weekly = max(t.id for t in weekly_items)

    missing_ids = sum(1 for t in items if t.id is None)
    clashing_ids = sorted({t.id for t in items if t.clash and t.id})

    id_parts = []
    if highest_numeric:
        id_parts.append(f"numeric (highest: {highest_numeric})")
    if highest_weekly:
        id_parts.append(f"weekly (highest: {highest_weekly})")
    if not id_parts:
        id_parts.append("none assigned")
    if missing_ids:
        id_parts.append(f"{missing_ids} without an ID")
    if clashing_ids:
        id_parts.append(f"clashing: {', '.join(clashing_ids)}")
    ids_desc = ", ".join(id_parts)

    declarations = orglib.parse(text).keyword_settings().declarations
    keywords_val = declarations[0].value if declarations else None

    archive_path = args.file.with_name(f"{args.file.name}_archive").resolve()
    archive_exists = archive_path.exists()

    fmt = getattr(args, "format", "plain")
    if fmt == "json":
        data = {
            "task_file": str(args.file.resolve()),
            "provenance": getattr(args, "provenance", None),
            "tasks_subtree": {
                "depth": depth,
                "start_line": start_line,
                "end_line": end_line,
            } if start != -1 else None,
            "counts": {
                "todo": todo_count,
                "done": done_count,
                "moot": moot_count,
                "total": total_count,
            },
            "ids": {
                "numeric": highest_numeric,
                "weekly": highest_weekly,
                "missing": missing_ids,
                "clashing": clashing_ids,
            },
            "keywords": keywords_val,
            "archive": {
                "path": str(archive_path),
                "exists": archive_exists,
            },
        }
        print(json.dumps(data, indent=2))
        return 0

    prov = getattr(args, "provenance", None)
    provenance_suffix = f" ({prov})" if prov else ""
    print(f"Task file:   {args.file.resolve()}{provenance_suffix}")
    print(f"Tasks:       {tasks_desc}")
    counts_str = f"TODO: {todo_count}, DONE: {done_count}, MOOT: {moot_count}"
    if other_count:
        counts_str += f", other: {other_count}"
    print(f"Counts:      {counts_str} (total: {total_count})")
    print(f"IDs:         {ids_desc}")
    print(f"Keywords:    {keywords_val or 'none declared'}")
    archive_status = "exists" if archive_exists else "does not exist"
    print(f"Archive:     {archive_path} ({archive_status})")
    return 0


def cmd_open(args: argparse.Namespace) -> int:
    return _change_state(args, "TODO")


# ---------------------------------------------------------------------------
# Subcommand: repair
# ---------------------------------------------------------------------------

def cmd_repair(args: argparse.Namespace) -> int:
    try:
        text = args.file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"cannot read task file {args.file}: {exc}", file=sys.stderr)
        return 1

    problems = _find_repair_problems(text)
    keywords = tasks.find_keyword_problems(text)
    dry_run = getattr(args, "dry_run", False)
    force = getattr(args, "force", False)

    for line_num, note in keywords.notices:
        print(f"line {line_num + 1}: note: {note}", file=sys.stderr)

    if not problems and not keywords.problems:
        if force and not dry_run:
            print("repair: no automated fixes available")
        return 0

    for line_num, desc, _ in problems:
        print(f"line {line_num + 1}: {desc}", file=sys.stderr)
    for problem in keywords.problems:
        print(f"line {problem.line_num + 1}: {problem.message}", file=sys.stderr)
        label = "fix" if problem.fix is not None else "suggestion"
        print(f"  {label}: {problem.suggestion}", file=sys.stderr)

    # Clashing heading identifiers: the first occurrence keeps its identifier
    # and later ones get tc- identifiers (docs/identifiers.md). The plan names
    # every heading it changes before anything is written.
    try:
        id_changes = tasks.plan_id_conflicts(text)
    except identifiers.IdentifierError as exc:
        print(f"repair: {exc}", file=sys.stderr)
        id_changes = ()
    if id_changes:
        print("identifier fix: the first occurrence keeps each identifier; "
              "source order is not proof of which task owned it", file=sys.stderr)
        for change in id_changes:
            print(
                f"  line {change.line_num + 1}: {change.old_id} -> "
                f"{change.new_id}  {change.title}",
                file=sys.stderr,
            )

    if dry_run:
        return 2

    fixes = [p.fix for p in keywords.problems if p.fix is not None]
    if not fixes and not id_changes:
        if force:
            print("repair: no automated fixes available; problems require manual editing")
        return 2

    is_interactive = sys.stdin.isatty() and sys.stdout.isatty()
    if not is_interactive and not force:
        print(
            "repair: interactive confirmation requires a TTY; use --dry-run or --force",
            file=sys.stderr,
        )
        return 1

    revised = text
    applied = []
    applied_ids: tuple[tasks.IdChange, ...] = ()
    id_summary = (
        f"Replace {len(id_changes)} clashing identifier(s) as listed above"
    )
    if id_changes:
        # Applied first: identifier fixes only rewrite heading lines in place,
        # so the keyword fixes' line numbers stay valid afterwards.
        accept = force
        if not force:
            try:
                answer = input(f"{id_summary}? [y]es, [N]o ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print()
                print("repair: cancelled; nothing written")
                return 2
            accept = answer in {"y", "yes"}
            if not accept:
                print(f"skipped: {id_summary}")
        if accept:
            revised = tasks.apply_id_changes(revised, id_changes)
            applied_ids = id_changes
    for fix in fixes:
        if not force:
            try:
                answer = input(f"{fix.summary}? [y]es, [N]o ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print()
                print("repair: cancelled; nothing written")
                return 2
            if answer not in {"y", "yes"}:
                print(f"skipped: {fix.summary}")
                continue
        revised = tasks.apply_keyword_fix(revised, fix)
        applied.append(fix)

    if not applied and not applied_ids:
        return 2
    # Apply only against the revision the plan inspected.
    try:
        current = args.file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"cannot read task file {args.file}: {exc}", file=sys.stderr)
        return 1
    if current != text:
        print("repair: the file changed while repair was running; nothing written",
              file=sys.stderr)
        return 1
    if applied_ids and any(
        desc.startswith("duplicate ID")
        for _, desc, _ in tasks.find_repair_problems(revised)
    ):
        print("repair: identifier clashes would remain; nothing written",
              file=sys.stderr)
        return 1
    core.atomic_write(args.file, revised)
    session = eventlog.new_session()
    eventlog.record_many(
        [
            eventlog.make_event(
                "ort", "repair", session=session, detail={"declaration": fix.line}
            )
            for fix in applied
        ]
        + [
            eventlog.make_event(
                "ort",
                "repair",
                session=session,
                task={"id": change.new_id, "title": change.title},
                detail={"replaced_id": change.old_id},
            )
            for change in applied_ids
        ],
        source_file=args.file,
    )
    for change in applied_ids:
        print(f"repair: line {change.line_num + 1}: {change.old_id} -> {change.new_id}")
    for fix in applied:
        print(f"repair: {fix.summary[0].lower()}{fix.summary[1:]}")

    # Re-diagnosed rather than deduced, as in pmgr repair.
    remaining = _find_repair_problems(revised)
    remaining_keywords = tasks.find_keyword_problems(revised).problems
    if remaining or remaining_keywords:
        print(f"repair: {len(remaining) + len(remaining_keywords)} problem(s) remain")
        return 2
    return 0


# ---------------------------------------------------------------------------
# Subcommand: apply
# ---------------------------------------------------------------------------

def cmd_apply(args: argparse.Namespace) -> int:
    text = args.file.read_text(encoding="utf-8")
    try:
        iso_year, week_num, monday = tasks.resolve_week_target(args.week, args.date)
        new_lines, block, week_id = tasks.apply_template(
            text, iso_year, week_num, monday, profile=args.template
        )
    except tasks.TemplateError as exc:
        print(f"apply: {exc}", file=sys.stderr)
        return 1

    if args.dry_run:
        for line in block:
            print(line)
        return 0

    _write_lines(args.file, new_lines)
    session = eventlog.new_session()
    generated = parse_org("* Tasks\n" + "\n".join(block) + "\n")
    events = []
    for item in generated:
        events.append(
            eventlog.make_event(
                "ort",
                "apply",
                session=session,
                task={"id": item.id, "title": item.text},
                detail={"template": args.template, "week": week_id[2:]},
            )
        )
    eventlog.record_many(events, source_file=args.file)
    print(f"applied template '{args.template}' as {week_id} "
          f"({len(block)} lines) to {args.file}")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: interactive
# ---------------------------------------------------------------------------

def cmd_interactive(args: argparse.Namespace) -> int:
    """Open the interactive task menu, showing open work by default.

    Same starting visibility as ``list``: a task file is mostly finished work,
    and the reason to open it is what is left. ``C-t`` and the ``v`` screen
    change it live. ``state`` is absent unless a ``list`` subcommand supplied
    it, so bare ``-i`` takes the same default ``list`` does.
    """
    from ortasklib import taskui

    return taskui.local_file_menu(
        args.file, filter_mode=getattr(args, "state", "todo")
    )


# ---------------------------------------------------------------------------
# Subcommand: log
# ---------------------------------------------------------------------------

def cmd_log(args: argparse.Namespace) -> int:
    """Read task activity without consulting it as task state."""
    try:
        day_start, since, until = eventlog.time_window(
            args.since, args.until, args.day_start
        )
        registry, _ = manager.resolve_registry()
        project = None
        file_filter = None
        if not args.all:
            canonical = args.file.expanduser().resolve()
            project = eventlog.project_for_file(canonical, registry)
            if project is None:
                file_filter = manager.friendly_path(canonical)
        events = eventlog.read_events(
            registry=registry,
            since=since,
            until=until,
            project=project,
            file=file_filter,
            limit=args.limit,
        )
    except ValueError as exc:
        print(f"log: {exc}", file=sys.stderr)
        return 1

    if args.format == "json":
        for event in events:
            sys.stdout.write(event.raw)
        return 0
    output = (
        eventlog.format_org(events, day_start=day_start)
        if args.format == "org"
        else eventlog.format_plain(events)
    )
    if output:
        print(output)
    return 0


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ortask.py",
        description="Query and edit TODO tasks in org-mode files.",
    )
    parser.add_argument(
        "--file", type=Path, default=None,
        help="org file to operate on (default: tasks.org, task.org, *.task.org, or compatibility names)",
    )
    parser.add_argument(
        "-i", "--interactive", action="store_true",
        help="open an interactive task menu for the resolved org file",
    )

    parser.add_argument(
        "--version", action="version", version=f"%(prog)s v{__version__}",
    )

    sub = parser.add_subparsers(dest="command")

    # Keep subparser registration alphabetical; argparse preserves this order.
    p_add = sub.add_parser("add", help="add a new task")
    p_add.add_argument("title", metavar="TITLE")
    p_add.add_argument("--parent", metavar="ID", default=None)

    p_apply = sub.add_parser(
        "apply", help="instantiate the * Template subtree as new tasks")
    p_apply.add_argument("--template", default="weekly",
                         help="template profile to apply (default: weekly)")
    p_apply.add_argument("--week", default=None,
                         help="target ISO week, e.g. 2026W26 or 26W26 (default: this week)")
    p_apply.add_argument("--date", default=None,
                         help="target date YYYY-MM-DD; derives the week when --week is omitted")
    p_apply.add_argument("--dry-run", action="store_true",
                         help="print the tasks that would be inserted without writing")

    p_archive = sub.add_parser(
        "archive", help="move DONE tasks or one task subtree to the archive")
    p_archive.add_argument("id", metavar="ID", nargs="?", default=None)

    comment.register(sub)

    p_done = sub.add_parser("done", help="mark a task DONE")
    p_done.add_argument("id", metavar="ID")
    p_done.add_argument(
        "--remove-blockers", action="store_true",
        help="remove unmet BLOCKER dependencies instead of asking (t0056.4)",
    )

    sub.add_parser("help", help="show this help message")

    import_issues.register(sub)

    p_info = sub.add_parser(
        "info", help="report task file metadata and database status"
    )
    group = p_info.add_mutually_exclusive_group()
    group.add_argument(
        "--file",
        dest="single_file",
        action="store_true",
        help="print only the canonical task file path",
    )
    group.add_argument(
        "--format",
        choices=["plain", "json"],
        default="plain",
        help="output format (plain or json)",
    )
    group.add_argument("--json", dest="format", action="store_const", const="json",
                       help="shorthand for --format json")

    sub.add_parser("init", help="create an empty dedicated task file")

    # list remains the default when no subcommand is supplied.
    p_list = sub.add_parser("list", help="print tasks")
    state_group = p_list.add_mutually_exclusive_group()
    state_group.add_argument("--todo", dest="state", action="store_const", const="todo",
                             help="show only open tasks (default)")
    state_group.add_argument("--done", dest="state", action="store_const", const="done",
                             help="show only completed tasks")
    state_group.add_argument("--all", dest="state", action="store_const", const="all",
                             help="show all tasks")
    p_list.set_defaults(state="todo")
    p_list.add_argument("--root-only", action="store_true")
    p_list.add_argument("--items", type=int, default=None)

    p_log = sub.add_parser("log", help="read the append-only activity log")
    p_log.add_argument("--since", metavar="WHEN", default=None)
    p_log.add_argument("--until", metavar="WHEN", default=None)
    p_log.add_argument("--all", action="store_true",
                       help="include events from every registered project")
    p_log.add_argument("--limit", type=int, default=None,
                       help="show only the newest N matching events")
    p_log.add_argument("--day-start", default="00:00", metavar="HH:MM")
    for command in (p_list, p_log):
        output = command.add_mutually_exclusive_group()
        output.add_argument("--format", choices=["plain", "json", "org"], default="plain")
        output.add_argument("--json", dest="format", action="store_const", const="json",
                            help="shorthand for --format json")

    p_open = sub.add_parser("open", help="reopen a task (DONE -> TODO)")
    p_open.add_argument("id", metavar="ID")

    pull.register(sub)

    push.register(sub)

    p_repair = sub.add_parser("repair", help="diagnose task tree problems and offer safe fixes")
    p_repair.add_argument("--dry-run", action="store_true",
                          help="report problems without modifying the file")
    p_repair.add_argument("--force", action="store_true",
                          help="apply all available fixes without prompting")
    p_repair.set_defaults(dry_run=False, force=False)

    roadmap.register(sub)

    p_show = sub.add_parser("show", help="show a single task by ID")
    p_show.add_argument("id", metavar="ID")
    p_show.add_argument(
        "--org", action="store_true",
        help="print the task's Org subtree exactly as the file has it",
    )

    status.register(sub)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "help":
        parser.print_help()
        return 0

    cmd = args.command or "list"

    if cmd == "import":
        return args.func(args)

    if cmd == "init" and args.interactive:
        print("init: --interactive is not supported", file=sys.stderr)
        return 1

    provenance = None
    if args.file is None:
        if cmd == "init":
            configured = os.environ.get("ORTASK_FILE")
            args.file = Path(configured) if configured else Path(DEFAULT_NEW_TASK_FILE)
        else:
            try:
                resolved, provenance = core.resolve_org_file_with_provenance()
            except OrgFileDiscoveryError as exc:
                if cmd == "info" and getattr(args, "single_file", False):
                    return 1
                print(exc, file=sys.stderr)
                return 1
            if resolved is None:
                if cmd == "info" and getattr(args, "single_file", False):
                    return 1
                if cmd == "log" and args.all and not args.interactive:
                    args.file = None
                elif cmd == "add" and not args.interactive:
                    args.file = Path(DEFAULT_NEW_TASK_FILE)
                else:
                    print("no org file found (create tasks.org or use --file)",
                          file=sys.stderr)
                    return 1
            else:
                args.file = resolved
    else:
        provenance = f"--file {args.file}"

    args.provenance = provenance

    if cmd == "info" and getattr(args, "single_file", False):
        if args.file is None or not args.file.exists():
            return 1
        print(args.file.resolve())
        return 0

    if cmd != "init" and args.file is not None and not args.file.exists():
        if (
            cmd == "add"
            and not args.interactive
            and _is_dedicated_task_file(args.file)
            and args.file.parent.exists()
        ):
            args.file.write_text("", encoding="utf-8")
        else:
            print(f"file not found: {args.file}", file=sys.stderr)
            return 1

    if args.interactive:
        return cmd_interactive(args)

    # For list, fill in defaults that argparse only sets when the
    # subcommand is explicitly given
    if cmd == "list" and args.command is None:
        args.state = "todo"
        args.root_only = False
        args.items = None
        args.format = "plain"

    dispatch = {
        "add": cmd_add,
        "apply": cmd_apply,
        "archive": cmd_archive,
        "done": cmd_done,
        "info": cmd_info,
        "init": cmd_init,
        "list": cmd_list,
        "log": cmd_log,
        "open": cmd_open,
        "repair": cmd_repair,
        "show": cmd_show,
    }

    handler = getattr(args, "func", None) or dispatch.get(cmd)
    if handler is None:
        parser.print_help()
        return 1
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
