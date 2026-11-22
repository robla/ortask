"""t0008: tasks without identifiers, clashing identifiers, and new ID forms.

Covers docs/identifiers.md: the tb-/tc-/th- grammar, lLINE selectors,
ambiguity refusal, tb- assignment on first edit, ancestry-based subtrees, the
guarded tc- repair, and the interactive and logging paths that used to assume
unique identifiers. Everything runs on fixture text or temporary files.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import orglib  # noqa: E402
import ortask  # noqa: E402
from orglib.syntax import HEADING_RE, TASK_ID_RE  # noqa: E402
from ortasklib import core, identifiers, log, manager, taskui, tasks  # noqa: E402

FIXED = datetime(2026, 11, 9, 6, 20, 2, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _pinned(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Pin the clock, keep the activity log off, and isolate config."""
    monkeypatch.setattr(identifiers, "now_utc", lambda: FIXED)
    monkeypatch.setenv("ORTASK_LOG", "off")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


# --- Grammar -----------------------------------------------------------------

@pytest.mark.parametrize("token", [
    "t0001", "t0001.2.3", "tw26W45", "tw2026w45.1",
    "tb-20261109-6K2", "tb-20261109-6K2-3Kx9a", "tb-20261109-6K2.1",
    "tc-3Kx9a-0060", "tc-3Kx9a-0060.1", "tc-3Kx9a-w26W45",
    "tc-3Kx9a-b-20261109-6K2", "tc-Ab12w-c-3Kx9a-0060", "th-a", "th-0123abcdef",
])
def test_recognized_identifiers(token: str) -> None:
    assert TASK_ID_RE.match(token)
    match = HEADING_RE.match(f"** TODO {token} Title")
    assert match and match.group("id") == token and match.group("text") == "Title"


@pytest.mark.parametrize("title", [
    "the report", "tbd later", "to do", "l10n strings", "l3 thing",
    "thx", "t12345 too long", "tb20261109-6K2 no hyphen",
    "tb-20261399-6K2 bad month", "tb-20261109-Z00 hour out of range",
    "tc-3Kx9z-0060 z is not base60", "tc-3Kx9-0060 four digits",
    "th-ABC uppercase hex",
])
def test_prefix_like_words_stay_in_the_title(title: str) -> None:
    match = HEADING_RE.match(f"** TODO {title}")
    assert match and match.group("id") is None and match.group("text") == title


def test_unnumbered_heading_shapes() -> None:
    cases = {
        "** TODO [#A] Buy supplies :errands:": ("A", None, "Buy supplies", "errands"),
        "** TODO": (None, None, "", None),
        "** TODO :tag:": (None, None, "", "tag"),
        "** TODO t0001": (None, "t0001", "", None),
        "** DONE t0001.2 Done sub       :research:": (None, "t0001.2", "Done sub", "research"),
    }
    for line, expected in cases.items():
        match = HEADING_RE.match(line)
        assert (match["priority"], match["id"], match["text"], match["tags"]) == expected
    assert HEADING_RE.match("** TODOS not a state") is None


def test_base60_and_timestamp_encoding() -> None:
    assert identifiers.b1060_timestamp(FIXED) == "20261109-6K2"
    assert identifiers.base60(123456, 4) == "0YHa"
    assert identifiers.base60(0, 5) == "00000"
    assert identifiers.base60(60 ** 5 - 1, 5) == "xxxxx"
    with pytest.raises(ValueError):
        identifiers.base60(60 ** 5, 5)
    # 22:20:02 PST on 2026-11-08 is the UTC date 2026-11-09.
    from datetime import timedelta
    pst = timezone(timedelta(hours=-8))
    local = datetime(2026, 11, 8, 22, 20, 2, tzinfo=pst)
    assert identifiers.b1060_timestamp(local) == "20261109-6K2"


def test_tb_and_tc_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    draws = iter([5, 5, 7])
    monkeypatch.setattr(identifiers, "randbelow", lambda n: next(draws))
    assert identifiers.new_tb_id([]) == "tb-20261109-6K2"
    taken = ["tb-20261109-6K2"]
    assert identifiers.new_tb_id(taken) == "tb-20261109-6K2-00005"
    # A redraw on collision, without another clock reading.
    assert identifiers.new_tb_id(taken + ["tb-20261109-6K2-00005"]) == (
        "tb-20261109-6K2-00007"
    )
    monkeypatch.setattr(identifiers, "randbelow", lambda n: n - 1)
    assert identifiers.new_tc_id("t0060", []) == "tc-xxxxx-0060"
    assert identifiers.new_tc_id("tw26W45", []) == "tc-xxxxx-w26W45"
    assert identifiers.new_tc_id("tb-20261109-6K2", []) == "tc-xxxxx-b-20261109-6K2"
    with pytest.raises(identifiers.IdentifierError):
        identifiers.new_tc_id("t0060", ["tc-xxxxx-0060"])


def test_generated_tc_ids_are_fixed_width_and_parse() -> None:
    for _ in range(200):
        new_id = identifiers.new_tc_id("t0060", [])
        assert re.fullmatch(r"tc-[0-9A-Za-x]{5}-0060", new_id)
        assert TASK_ID_RE.match(new_id)


# --- Parsing, refs, and lookup -------------------------------------------------

TEXT = """\
* Tasks
** TODO [#A] Buy supplies :errands:
** TODO t0060 Write docs
*** TODO t0060.1 Outline
** TODO t0060 Fix bug
*** Notes
**** TODO t0060.1 Reproduce
*** TODO tb-20261108-N3f Ask upstream
** TODO the report
"""


def test_refs_and_display_ids() -> None:
    items = orglib.parse(TEXT).tasks()
    assert [item.id for item in items] == [
        None, "t0060", "t0060.1", "t0060", "t0060.1", "tb-20261108-N3f", None,
    ]
    assert [item.ref for item in items] == [
        "l2", "l3", "l4", "l5", "l7", "tb-20261108-N3f", "l9",
    ]
    assert [core.display_id(item) for item in items] == [
        "l2", "t0060!l3", "t0060.1!l4", "t0060!l5", "t0060.1!l7",
        "tb-20261108-N3f", "l9",
    ]
    assert "None" not in tasks.format_plain(items)
    assert json.loads(tasks.format_json(items))[0]["id"] is None


def test_lookup_refuses_ambiguity_and_resolves_lines() -> None:
    items = orglib.parse(TEXT).tasks()
    with pytest.raises(core.AmbiguousTask) as excinfo:
        core.find_by_id(items, "t0060")
    assert [item.line_num for item in excinfo.value.matches] == [2, 4]
    assert core.find_by_id(items, "l5").text == "Fix bug"
    assert core.find_by_id(items, "l6") is None      # a non-task heading
    assert core.find_by_id(items, "l0") is None
    assert core.find_by_id(items, "l999") is None
    assert core.find_by_id(items, "tb-20261108-N3f").text == "Ask upstream"
    assert core.normalize_id("l42") == "l42"
    assert core.normalize_id("tb-20261108-N3f") == "tb-20261108-N3f"
    assert core.normalize_id("42") == "t0042"
    assert core.normalize_id("26W45") == "tw26W45"


def test_subtrees_follow_heading_ancestry() -> None:
    # The second t0060's subtree holds a child under a non-task heading and a
    # child whose ID does not extend the parent's.
    shown = tasks.show_lines(TEXT, "l5")
    assert shown[0] == "** TODO t0060 Fix bug"
    assert "**** TODO t0060.1 Reproduce" in shown
    assert "*** TODO tb-20261108-N3f Ask upstream" in shown
    assert "*** TODO t0060.1 Outline" not in shown


def test_headings_in_blocks_are_headings_as_in_org() -> None:
    text = (
        "* Tasks\n** TODO t0001 A\n#+begin_example\n** TODO Inside\n"
        "#+end_example\n#+begin_src org\n,** TODO Escaped\n#+end_src\n"
    )
    assert [item.text for item in orglib.parse(text).tasks()] == ["A", "Inside"]
    assert [entry.title for entry in orglib.parse(text).outline()] == [
        "Tasks", "TODO t0001 A", "TODO Inside",
    ]


# --- First-edit assignment ------------------------------------------------------

def test_state_change_assigns_tb_in_the_same_edit() -> None:
    lines = tasks.change_state(TEXT, "l2", "DONE")
    assert lines[1] == "** DONE [#A] tb-20261109-6K2 Buy supplies :errands:"
    assert lines[2:] == TEXT.splitlines()[2:]
    # No change means no assignment.
    assert tasks.change_state(TEXT, "l2", "TODO") is None


def test_every_edit_kind_assigns_and_preserves_the_line() -> None:
    text = "* Tasks\n** TODO Plain\nbody\n"
    assert tasks.change_text(text, "l2", "Renamed")[1] == "** TODO tb-20261109-6K2 Renamed"
    assert tasks.change_priority(text, "l2", "B")[1] == "** TODO [#B] tb-20261109-6K2 Plain"
    assert tasks.change_body(text, "l2", "new body")[1:] == [
        "** TODO tb-20261109-6K2 Plain", "new body",
    ]
    # A title that would itself read as an identifier is refused.
    with pytest.raises(ValueError):
        tasks.change_text(text, "l2", "t0005 sneaky")


def test_same_second_batch_gets_distinct_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    draws = iter([1, 2, 3])
    monkeypatch.setattr(identifiers, "randbelow", lambda n: next(draws))
    text = "* Tasks\n** TODO Parent\n*** TODO One\n*** TODO Two\n"
    revised, changed = tasks.change_subtree_state(text, "l2")
    assert changed == 3
    ids = [item.id for item in orglib.parse(revised).tasks()]
    assert ids == ["tb-20261109-6K2", "tb-20261109-6K2-00001", "tb-20261109-6K2-00002"]


def test_add_under_unnumbered_parent_numbers_the_parent_first() -> None:
    text = "* Tasks\n** TODO Parent\nbody\n*** Notes\n** TODO t0002 Next\n"
    lines, new_id = tasks.add_task(text, "Child", "l2")
    assert new_id == "tb-20261109-6K2.1"
    assert lines == [
        "* Tasks", "** TODO tb-20261109-6K2 Parent", "body", "*** Notes",
        "*** TODO tb-20261109-6K2.1 Child", "** TODO t0002 Next",
    ]


def test_archive_moves_an_unnumbered_task_without_assigning() -> None:
    result = tasks.archive_tasks(
        "* Tasks\n** DONE Finished\n** TODO t0002 Next\n", "",
        source_file="/tmp/tasks.org", task_id="l2",
        archived_at=datetime(2026, 11, 9, 12, 0),
    )
    assert result.task_ids == ("l2",)
    assert "* DONE Finished" in result.archive_text.splitlines()
    assert "tb-" not in result.archive_text


# --- CLI ------------------------------------------------------------------------

def test_cli_refuses_ambiguous_ids_and_accepts_lines(tmp_path: Path, capsys) -> None:
    org = write(tmp_path / "tasks.org", TEXT)
    assert ortask.cmd_show(argparse.Namespace(file=org, id="t0060")) == 1
    err = capsys.readouterr().err
    assert "ambiguous" in err and "l3, l5" in err
    assert ortask.cmd_done(argparse.Namespace(file=org, id="t0060")) == 1
    assert org.read_text(encoding="utf-8") == TEXT

    assert ortask.cmd_show(argparse.Namespace(file=org, id="l2")) == 0
    assert org.read_text(encoding="utf-8") == TEXT   # show never assigns

    assert ortask.cmd_done(argparse.Namespace(file=org, id="l5")) == 0
    assert org.read_text(encoding="utf-8").splitlines()[4] == "** DONE t0060 Fix bug"

    assert ortask.cmd_done(argparse.Namespace(file=org, id="l2")) == 0
    assert "assigned tb-20261109-6K2 to line 2" in capsys.readouterr().out
    assert ortask.cmd_show(argparse.Namespace(file=org, id="l6")) == 1
    assert "task not found: l6" in capsys.readouterr().err


def test_repair_plans_tc_ids_and_keeps_independent_children(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setattr(identifiers, "randbelow", lambda n: 1234567)
    changes = tasks.plan_id_conflicts(TEXT)
    prefix = "tc-" + identifiers.base60(1234567, 5)
    assert [(c.line_num + 1, c.old_id, c.new_id) for c in changes] == [
        (5, "t0060", f"{prefix}-0060"),
        (7, "t0060.1", f"{prefix}-0060.1"),
    ]
    # Weekly IDs clash canonically.
    weekly = "* Tasks\n** TODO tw26W45 a\n** TODO tw2026w45 b\n"
    assert tasks.find_repair_problems(weekly)[0][1].startswith("duplicate ID tw2026w45")
    # Missing IDs are never a repair problem.
    assert tasks.find_repair_problems("* Tasks\n** TODO Plain\n") == []

    org = write(tmp_path / "tasks.org", TEXT)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    assert ortask.cmd_repair(argparse.Namespace(file=org, dry_run=False, force=True)) == 0
    repaired = org.read_text(encoding="utf-8")
    assert f"** TODO {prefix}-0060 Fix bug" in repaired
    assert f"**** TODO {prefix}-0060.1 Reproduce" in repaired
    assert "*** TODO tb-20261108-N3f Ask upstream" in repaired
    assert "** TODO [#A] Buy supplies :errands:" in repaired   # untouched
    assert tasks.find_repair_problems(repaired) == []


def test_repair_writes_nothing_if_the_file_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    org = write(tmp_path / "tasks.org", TEXT)
    real_plan = tasks.plan_id_conflicts

    def plan_then_edit(text: str):
        changes = real_plan(text)
        org.write_text(text + "** TODO t0099 Added meanwhile\n", encoding="utf-8")
        return changes

    monkeypatch.setattr(tasks, "plan_id_conflicts", plan_then_edit)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    assert ortask.cmd_repair(argparse.Namespace(file=org, dry_run=False, force=True)) == 1
    assert "changed while repair was running" in capsys.readouterr().err
    assert "tc-" not in org.read_text(encoding="utf-8")


def test_info_reports_missing_and_clashing(tmp_path: Path, capsys) -> None:
    org = write(tmp_path / "tasks.org", TEXT)
    assert ortask.cmd_info(argparse.Namespace(file=org, format="json", provenance=None)) == 0
    ids = json.loads(capsys.readouterr().out)["ids"]
    assert ids["missing"] == 2 and ids["clashing"] == ["t0060", "t0060.1"]


def test_pmgr_summary_counts_clashing_tasks(tmp_path: Path) -> None:
    # Duplicate IDs produce a source status while every matching task remains visible.
    registry = tmp_path / "registry"
    project = tmp_path / "proj"
    project.mkdir()
    org = write(project / "tasks.org", TEXT)
    entry = registry / "proj"
    entry.mkdir(parents=True)
    (entry / "proj").symlink_to(project)
    (entry / "tasks.org").symlink_to(org)
    [record] = manager.summarize_projects(registry)
    assert "warning" not in record
    assert record["status"] == "duplicate_ids"
    assert record["clashing_ids"] == ["t0060", "t0060.1"]
    assert [t["id"] for t in record["tasks"]] == [None, "t0060", "t0060", None]
    assert record["tasks"][0]["line"] == 2


# --- Session identity, logging, and the interactive list ------------------------

def test_remap_ref_follows_tasks_through_edits() -> None:
    before = "* Tasks\n** TODO Plain\n** TODO Other\n"
    assigned = core.lines_to_text(tasks.change_state(before, "l2", "DONE"))
    assert core.remap_ref(before, assigned, "l2") == "tb-20261109-6K2"
    shifted = "* Tasks\n** TODO New first\n" + before.split("\n", 1)[1]
    assert core.remap_ref(before, shifted, "l3") == "l4"
    assert core.remap_ref(before, "* Tasks\n", "l2") is None


def test_tracked_ref_never_lands_on_another_heading() -> None:
    buf = SimpleNamespace(text="* Tasks\n** TODO A\n** TODO B\n")
    buf.read = lambda: buf.text
    ref = taskui._TrackedRef(buf, "l3")
    buf.text = "* Tasks\n** TODO Z inserted\n** TODO A\n** TODO B\n"
    assert ref() == "l4"
    buf.text = "* Tasks\n"
    assert ref() == taskui._TrackedRef.LOST
    assert core.find_by_id(orglib.parse(buf.text).tasks(), ref()) is None


def test_log_pairs_first_edit_of_an_unnumbered_task() -> None:
    before = "* Tasks\n** TODO Plain\n** TODO t0002 Kept\n"
    after = core.lines_to_text(tasks.change_state(before, "l2", "DONE"))
    pairs = log._paired_tasks(before, after)
    assert [(old.id, new.id) for old, new in pairs] == [
        (None, "tb-20261109-6K2"), ("t0002", "t0002"),
    ]


def test_interactive_list_accepts_duplicates_and_unnumbered(tmp_path: Path) -> None:
    buf = SimpleNamespace(path=tmp_path / "tasks.org", read=lambda: TEXT)
    items = taskui.load_menu_items(buf)
    labels = [item.label for item in items]
    assert labels[0] == "[TODO] l2 Buy supplies"
    assert "[TODO] t0060!l5 Fix bug" in labels
    parent_ids, child_ids, _ = taskui._task_tree(items, TEXT)
    assert parent_ids["l7"] == "l5"            # through the non-task heading
    assert parent_ids["tb-20261108-N3f"] == "l5"
    assert child_ids["l3"] == ["l4"]
