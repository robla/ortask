"""``pmgr report`` (t0058): the report model, the standard layout, the command.

See ``docs/report.md``. Every test builds its own registry under ``tmp_path``.
"""

from __future__ import annotations

import argparse
import os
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


AGE_NS = int((NOW.timestamp() - 3 * 86400) * 1_000_000_000)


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
        ** TODO [#B] Unnumbered heading
        """)
    zeta = write(tmp_path / "src" / "zeta" / "tasks.org", """\
        * Tasks
        ** TODO [#A] t0001 Zeta urgent
        :PROPERTIES:
        :ID: zeta-1
        :END:
        ** TODO [#B] t0002 Zeta normal
        ** TODO [#C] t0003 Zeta low
        ** TODO t0004 Zeta waiting
        :PROPERTIES:
        :BLOCKER: ids(zeta-1)
        :END:
        """)
    beta = write(tmp_path / "src" / "beta" / "tasks.org", """\
        * Tasks
        ** TODO [#A] t0001 Beta urgent
        *** TODO [#A] t0001.1 Beta urgent child
        ** TODO [#B] t0002 Beta normal
        """)
    done = write(tmp_path / "src" / "done" / "tasks.org",
                 "* Tasks\n** DONE t0001 All finished\n")
    clash = write(tmp_path / "src" / "clash" / "tasks.org", """\
        * Tasks
        ** TODO t0001 First
        ** TODO t0001 Second
        """)
    for org in (alpha, zeta, beta, done, clash):
        os.utime(org, ns=(AGE_NS, AGE_NS))
        register(reg, org.parent.name, org.parent)
    empty_dir = tmp_path / "src" / "notasks"
    empty_dir.mkdir()
    register(reg, "notasks", empty_dir)
    # zeta sorts first: project priority outranks the name.
    write(reg / "projects.org", """\
        * [#A] zeta
        :PROPERTIES:
        :DESCRIPTION: The urgent one
        :END:
        * [#C] alpha
        * [#C] clash
        """)
    return reg


def build(reg: Path) -> report.Report:
    return report.build_report(reg, "~/registry", now=NOW)


def test_projects_follow_registry_priority_then_name(registry: Path) -> None:
    names = [s.name for s in build(registry).projects]
    assert names == ["zeta", "alpha", "clash", "beta", "done", "notasks"]


def test_high_priority_weighs_project_priority(registry: Path) -> None:
    # An [A] project contributes [#A] and [#B]; another prioritized project
    # only [#A]; an unprioritized project is only counted.
    groups = build(registry).high_priority()
    assert [(g.section.name, [t.ref for t in g.tasks], g.summary_count)
            for g in groups] == [
        ("zeta", ["t0001", "t0002"], 0),
        ("alpha", ["t0001.1"], 0),
        ("beta", [], 2),
    ]


def test_high_priority_levels() -> None:
    assert report.high_priority_levels("A") == ("A", "B")
    assert report.high_priority_levels("B") == ("A",)
    assert report.high_priority_levels("C") == ("A",)


def test_open_tree_keeps_closed_parents_of_open_work(registry: Path) -> None:
    alpha = next(s for s in build(registry).projects if s.name == "alpha")

    def shape(tasks):
        return [(t.ref, t.record["state"], shape(t.children)) for t in tasks]

    assert shape(alpha.tasks) == [
        ("t0001", "TODO", [("t0001.1", "TODO", [("t0001.1.1", "TODO", [])])]),
        ("t0002", "DONE", [("t0002.1", "TODO", [])]),
        ("l9", "TODO", []),
    ]


def test_standard_layout(registry: Path, tmp_path: Path) -> None:
    text = report.render_standard(build(registry))
    src = manager.friendly_path(tmp_path / "src")
    expected = textwrap.dedent(f"""\
        Project report                                              Registry: ~/registry
        2026-11-22 12:00 UTC · open only · priority order

        Projects
          [A] zeta            4 open        3d    The urgent one
          [C] alpha           2 open        3d
          [C] clash           2 open        3d
          [ ] beta            2 open        3d
          [ ] done            0 open        3d
          [ ] notasks         (no task file)  -

        High priority
        [A] zeta
          TODO    t0001 [#A] Zeta urgent                                              :2
          TODO    t0002 [#B] Zeta normal                                              :6
        [C] alpha
          TODO    t0001.1 [#A] Urgent nested :work:                                   :3
        [ ] beta  ·  2 [#A] tasks, listed below

        [A] zeta  ·  {src}/zeta  ·  tasks.org  ·  4 open  ·  3d
          The urgent one
          TODO    t0001 [#A] Zeta urgent                                              :2
          TODO    t0002 [#B] Zeta normal                                              :6
          TODO    t0003 [#C] Zeta low                                                 :7
          TODO    t0004 Zeta waiting [blocked]                                        :8

        [C] alpha  ·  {src}/alpha  ·  tasks.org  ·  2 open  ·  3d
          TODO    t0001 Alpha root                                                    :2
          TODO      t0001.1 [#A] Urgent nested :work:                                 :3
          TODO        t0001.1.1 Deeper                                                :4
          DONE    t0002 Closed parent                                                 :6
          TODO      t0002.1 Still open under closed parent                            :7
          TODO    l9 [#B] Unnumbered heading                                          :9

        [C] clash  ·  {src}/clash  ·  tasks.org  ·  2 open  ·  3d
          TODO    l2 First                                                            :2
          TODO    l3 Second                                                           :3

        [ ] beta  ·  {src}/beta  ·  tasks.org  ·  2 open  ·  3d
          TODO    t0001 [#A] Beta urgent                                              :2
          TODO      t0001.1 [#A] Beta urgent child                                    :3
          TODO    t0002 [#B] Beta normal                                              :4
        """)
    assert text == expected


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

    by_name = {s.name: s for s in build(reg).projects}
    assert by_name["bad"].status == "unreadable"
    assert by_name["broken"].status == "broken"
    assert by_name["plain"].status == "empty"
    # Problems appear in the project table, as in pmgr -i, and get no section.
    text = report.render_standard(build(reg))
    rows = {line.split()[2]: line for line in text.splitlines()
            if line.startswith("  [ ] ")}
    assert "(unreadable)" in rows["bad"]
    assert "(broken" in rows["broken"]
    assert "(no tasks)" in rows["plain"]
    assert "\n[ ] bad  ·" not in text and "\n[ ] plain  ·" not in text


def test_empty_registry(tmp_path: Path) -> None:
    reg = tmp_path / "registry"
    reg.mkdir()
    text = report.render_standard(build(reg))
    assert text.endswith("Projects\n  (no registered projects)\n\nHigh priority\n  (none)\n")


def test_report_never_writes(registry: Path, tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("ORTASK_LOG", "on")
    before = snapshot(tmp_path)
    args = argparse.Namespace(registry=str(registry), layout="standard", no_pager=False)
    assert report_cmd.run_report(args) == 0
    assert "\nHigh priority\n" in capsys.readouterr().out
    assert snapshot(tmp_path) == before


def _args(registry: Path, **kw) -> argparse.Namespace:
    return argparse.Namespace(registry=str(registry), layout="standard", **kw)


def test_pager_only_on_a_terminal(registry: Path, monkeypatch, capsys) -> None:
    paged: list[str] = []
    monkeypatch.setattr(report_cmd, "_page", lambda text: paged.append(text) or True)

    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    assert report_cmd.run_report(_args(registry, no_pager=False)) == 0
    assert paged == [] and "Project report" in capsys.readouterr().out

    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert report_cmd.run_report(_args(registry, no_pager=True)) == 0
    assert paged == [] and "Project report" in capsys.readouterr().out

    assert report_cmd.run_report(_args(registry, no_pager=False)) == 0
    assert len(paged) == 1 and capsys.readouterr().out == ""


def test_unstartable_pager_falls_back_to_stdout(registry: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("PAGER", "/nonexistent/pager")
    monkeypatch.setattr(report_cmd, "DEFAULT_PAGER", "/nonexistent/less")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert report_cmd.run_report(_args(registry, no_pager=False)) == 0
    assert "Project report" in capsys.readouterr().out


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


def test_brief_report(registry: Path, monkeypatch, capsys) -> None:
    # Brief counts open descendants, limits priority rows, and names issues.
    source = registry / "zeta" / "tasks.org"
    with source.open("a") as org:
        for number in range(5, 9):
            org.write(f"** TODO [#A] t{number:04d} Extra urgent task\n")
    monkeypatch.setattr(sys, "argv", [
        "pmgr", "report", "--registry", str(registry), "--layout", "brief", "--no-pager",
    ])
    assert projmgr.main() == 0
    out = capsys.readouterr().out
    assert "6 registered · 18 open tasks" in out
    assert "[A] zeta  t0001 [#A] Zeta urgent" in out
    assert "… 2 more high-priority tasks" in out
    assert "2 [#A] tasks in unprioritized projects" in out
    assert "clash  Duplicate task IDs" in out
    assert "notasks  Missing task file" in out
    assert "Still open under closed parent" not in out
    assert "Beta urgent" not in out


def test_report_help_topic(tmp_path: Path, monkeypatch, capsys) -> None:
    # The topic works with an absent registry and quotes it in drill-down commands.
    registry = tmp_path / "missing registry"
    monkeypatch.setattr(sys, "argv", ["pmgr", "help", "report", "--registry", str(registry)])
    assert projmgr.main() == 0
    out = capsys.readouterr().out
    assert f"pmgr --registry '{registry}' report" in out
    assert f"pmgr --registry '{registry}' -i" in out
    assert not registry.exists()

    monkeypatch.setattr(sys, "argv", ["pmgr", "help"])
    assert projmgr.main() == 0
    assert capsys.readouterr().out.startswith("usage:")
