"""``pmgr report`` (t0058): the report model, the standard layout, the command.

See ``docs/report.md``. Every test builds its own registry under ``tmp_path``.
"""

from __future__ import annotations

import argparse
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import projmgr  # noqa: E402
from ortasklib import manager, report  # noqa: E402
from projmgr_cmds import report as report_cmd  # noqa: E402

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)


def write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).lstrip(), encoding="utf-8")
    return path


def register(registry: Path, name: str, project_dir: Path) -> Path:
    entry = registry / name
    entry.mkdir(parents=True, exist_ok=True)
    (entry / project_dir.name).symlink_to(project_dir)
    org_file = manager.choose_org_file(project_dir)
    if org_file is not None:
        (entry / org_file.name).symlink_to(org_file)
    return entry


def snapshot(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and not p.is_symlink()}


@pytest.fixture
def registry(tmp_path: Path) -> Path:
    reg = tmp_path / "registry"
    alpha = write(tmp_path / "src" / "alpha" / "tasks.org", """\
        * Tasks
        ** TODO t0001 Alpha root
        *** TODO [#A] t0001.1 Urgent nested :work:
        **** TODO t0001.1.1 Deeper
        *** DONE t0001.2 Finished child
        ** DONE t0002 Closed parent
        *** TODO t0002.1 Still open under closed parent
        ** DONE t0003 Fully closed
        ** TODO Unnumbered heading
        """)
    register(reg, "alpha", alpha.parent)
    zeta = write(tmp_path / "src" / "zeta" / "tasks.org", """\
        * Tasks
        ** TODO [#A] t0001 Zeta urgent
        ** TODO [#B] t0002 Zeta normal
        """)
    register(reg, "zeta", zeta.parent)
    done = write(tmp_path / "src" / "done" / "tasks.org",
                 "* Tasks\n** DONE t0001 All finished\n")
    register(reg, "done", done.parent)
    clash = write(tmp_path / "src" / "clash" / "tasks.org", """\
        * Tasks
        ** TODO t0001 First
        ** TODO t0001 Second
        """)
    register(reg, "clash", clash.parent)
    empty_dir = tmp_path / "src" / "notasks"
    empty_dir.mkdir()
    register(reg, "notasks", empty_dir)
    # zeta sorts first: project priority outranks the name.
    write(reg / "projects.org", """\
        * [#A] zeta
        :PROPERTIES:
        :DESCRIPTION: The urgent one
        :END:
        * alpha
        """)
    return reg


def build(reg: Path) -> report.Report:
    return report.build_report(reg, "~/registry", now=NOW)


def test_projects_follow_registry_priority_then_name(registry: Path) -> None:
    names = [s.name for s in build(registry).projects]
    assert names == ["zeta", "alpha", "clash", "done", "notasks"]


def test_high_priority_collects_open_a_tasks_at_any_depth(registry: Path) -> None:
    groups = build(registry).high_priority()
    assert [(s.name, [t.ref for t in tasks]) for s, tasks in groups] == [
        ("zeta", ["t0001"]),
        ("alpha", ["t0001.1"]),
    ]


def test_open_tree_keeps_closed_parents_of_open_work(registry: Path) -> None:
    alpha = next(s for s in build(registry).projects if s.name == "alpha")

    def shape(tasks):
        return [(t.ref, t.record["state"], shape(t.children)) for t in tasks]

    assert shape(alpha.tasks) == [
        ("t0001", "TODO", [("t0001.1", "TODO", [("t0001.1.1", "TODO", [])])]),
        ("t0002", "DONE", [("t0002.1", "TODO", [])]),
        ("l9", "TODO", []),
    ]
    assert alpha.tasks[0].location.endswith("alpha/tasks.org:2")


def test_standard_layout(registry: Path, tmp_path: Path) -> None:
    text = report.render_standard(build(registry))
    alpha = manager.friendly_path(tmp_path / "src" / "alpha" / "tasks.org")
    zeta = manager.friendly_path(tmp_path / "src" / "zeta" / "tasks.org")
    clash = manager.friendly_path(tmp_path / "src" / "clash" / "tasks.org")
    assert text == textwrap.dedent(f"""\
        TODO report
        Registry: ~/registry
        Generated: 2026-11-22 12:00 UTC

        == High priority ==
        zeta
          t0001 [#A] Zeta urgent  {zeta}:2
        alpha
          t0001.1 [#A] Urgent nested :work:  {alpha}:3

        == zeta [#A] — The urgent one ==
        t0001 [#A] Zeta urgent  {zeta}:2
        t0002 [#B] Zeta normal  {zeta}:3

        == alpha ==
        t0001 Alpha root  {alpha}:2
          t0001.1 [#A] Urgent nested :work:  {alpha}:3
            t0001.1.1 Deeper  {alpha}:4
        DONE t0002 Closed parent  {alpha}:6
          t0002.1 Still open under closed parent  {alpha}:7
        l9 Unnumbered heading  {alpha}:9

        == clash ==
        (duplicate_ids: clashing IDs: t0001)
        l2 First  {clash}:2
        l3 Second  {clash}:3

        == done ==
        (no open tasks)

        == notasks ==
        (no task file)
        """)


def test_problem_sources_are_named(tmp_path: Path) -> None:
    reg = tmp_path / "registry"
    bad = tmp_path / "src" / "bad" / "tasks.org"
    bad.parent.mkdir(parents=True)
    bad.write_bytes(b"\xff")
    register(reg, "bad", bad.parent)
    headingless = write(tmp_path / "src" / "plain" / "tasks.org", "Just notes\n")
    register(reg, "plain", headingless.parent)
    broken = reg / "broken"
    broken.mkdir()
    (broken / "gone").symlink_to(tmp_path / "src" / "gone")

    text = report.render_standard(build(reg))
    assert "== bad ==\n(unreadable: " in text
    assert "== broken ==\n(broken" in text
    assert "== plain ==\n(empty: no parseable tasks found)\n" in text


def test_empty_registry(tmp_path: Path) -> None:
    reg = tmp_path / "registry"
    reg.mkdir()
    text = report.render_standard(build(reg))
    assert "== High priority ==\n(none)\n\n(no registered projects)\n" in text


def test_report_never_writes(registry: Path, tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("ORTASK_LOG", "on")
    before = snapshot(tmp_path)
    args = argparse.Namespace(registry=str(registry), layout="standard", no_pager=False)
    assert report_cmd.run_report(args) == 0
    assert "== High priority ==" in capsys.readouterr().out
    assert snapshot(tmp_path) == before


def _args(registry: Path, **kw) -> argparse.Namespace:
    return argparse.Namespace(registry=str(registry), layout="standard", **kw)


def test_pager_only_on_a_terminal(registry: Path, monkeypatch, capsys) -> None:
    paged: list[str] = []
    monkeypatch.setattr(report_cmd, "_page", lambda text: paged.append(text) or True)

    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    assert report_cmd.run_report(_args(registry, no_pager=False)) == 0
    assert paged == [] and "TODO report" in capsys.readouterr().out

    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert report_cmd.run_report(_args(registry, no_pager=True)) == 0
    assert paged == [] and "TODO report" in capsys.readouterr().out

    assert report_cmd.run_report(_args(registry, no_pager=False)) == 0
    assert len(paged) == 1 and capsys.readouterr().out == ""


def test_unstartable_pager_falls_back_to_stdout(registry: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("PAGER", "/nonexistent/pager")
    monkeypatch.setattr(report_cmd, "DEFAULT_PAGER", "/nonexistent/less")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert report_cmd.run_report(_args(registry, no_pager=False)) == 0
    assert "TODO report" in capsys.readouterr().out


def test_missing_registry_exits_1(tmp_path: Path, capsys) -> None:
    args = _args(tmp_path / "nowhere", no_pager=True)
    assert report_cmd.run_report(args) == 1
    assert "project directory not found" in capsys.readouterr().err


def test_parser_registers_report_alphabetically() -> None:
    parser = projmgr.build_parser()
    args = parser.parse_args(["report", "--no-pager", "--layout", "standard"])
    assert args.command == "report" and args.no_pager
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    names = list(sub.choices)
    assert names.index("repair") < names.index("report") < names.index("rm")
