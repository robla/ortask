"""Sparse batch sync (t0060.4) against a fake GitHub."""

from __future__ import annotations

import argparse
import io
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from ortask_cmds import pull, push, status
from ortasklib import githubsync, upstream_github

REPO = "electorama/awt"
TEXT = """#+ORTASK_GITHUB: electorama/awt state=open label=bug
* Tasks
** TODO t0001 One  :bug:
:PROPERTIES:
:GH_ISSUE: electorama/awt#1
:END:
** TODO t0002 Two  :bug:
:PROPERTIES:
:GH_ISSUE: electorama/awt#2
:END:
** TODO t0003 Three  :bug:
:PROPERTIES:
:GH_ISSUE: electorama/awt#3
:GH_SYNC: no
:END:
"""


def fields(title, state="open", labels=("bug",)):
    return {"title": title, "state": state, "description": "", "labels": list(labels)}


def row(number, title, *, state="open", reason=None, labels=("bug",), comments=0):
    return {
        "number": number, "title": title, "state": state, "state_reason": reason,
        "body": "", "labels": [{"name": name} for name in labels], "comments": comments,
    }


class Page(io.BytesIO):
    def __init__(self, item):
        super().__init__(json.dumps(item).encode())
        self.headers = {"Link": ""}


class FakeGitHub:
    def __init__(self, issues):
        self.issues = {issue["number"]: issue for issue in issues}
        self.listings = []
        self.patches = []

    def __call__(self, req, *, timeout):
        url = urlsplit(req.full_url)
        parts = url.path.split("/")
        if req.get_method() == "PATCH":
            number = int(parts[-1])
            changes = json.loads(req.data)
            self.patches.append((number, changes))
            self.issues[number] = dict(self.issues[number], **changes)
            return Page(self.issues[number])
        if url.path == f"/repos/{REPO}/issues":
            self.listings.append(parse_qs(url.query))
            return Page(list(self.issues.values()))
        if parts[-1] == "comments":
            return Page([])
        return Page(self.issues[int(parts[-1])])


@pytest.fixture
def setup(tmp_path, monkeypatch, pacific):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("GH_TOKEN", "secret")
    path = tmp_path / "tasks.org"
    path.write_text(TEXT)
    for number, title in [(1, "One"), (2, "Two"), (3, "Three")]:
        githubsync.write_base(REPO, number, fields(title))
    githubsync.write_sync_state(path, REPO, {"since": "2026-12-01T00:00:00Z", "pending": []})
    return path


def args(path, **options):
    values = {"file": path, "id": None, "dry_run": False, "resolve": None}
    values.update(options)
    return argparse.Namespace(**values)


def test_batch_pull_merges_links_and_adds_new_issues_in_scope(setup, monkeypatch):
    fake = FakeGitHub([
        row(1, "One renamed"),
        row(2, "Two", state="closed", reason="completed", labels=()),  # out of filter, still linked
        row(3, "Three changed"),  # excluded
        row(7, "Seven"),  # new and in scope
        row(8, "Eight", labels=("docs",)),  # new, wrong label
        row(9, "Nine", state="closed", reason="completed"),  # new, wrong state
    ])
    monkeypatch.setattr(upstream_github, "urlopen", fake)
    assert pull.run_pull(args(setup)) == 0
    assert fake.listings == [{"state": ["all"], "per_page": ["100"], "since": ["2026-12-01T00:00:00Z"]}]
    text = setup.read_text()
    assert "** TODO t0001 One renamed  :bug:" in text
    assert "** DONE t0002 Two\n" in text
    assert "** TODO t0003 Three  :bug:" in text
    assert "** TODO t0007 Seven  :bug:\n:PROPERTIES:\n:GH_ISSUE: electorama/awt#7" in text
    assert "Eight" not in text and "Nine" not in text
    assert githubsync.read_base(text, REPO, 7)["title"] == "Seven"
    since = githubsync.read_sync_state(setup, REPO)["since"]
    assert since > "2026-12-01T00:00:00Z"


def test_conflicts_are_skipped_and_retried(setup, monkeypatch, capsys):
    setup.write_text(TEXT.replace("t0002 Two ", "t0002 Local two "))
    fake = FakeGitHub([row(1, "One renamed"), row(2, "Remote two")])
    monkeypatch.setattr(upstream_github, "urlopen", fake)
    assert pull.run_pull(args(setup)) == 2
    text = setup.read_text()
    assert "t0001 One renamed" in text and "t0002 Local two" in text
    assert "conflict in title" in capsys.readouterr().out
    assert githubsync.read_sync_state(setup, REPO)["pending"] == [2]

    # The next listing no longer includes #2, but the pending issue is refetched.
    fake.issues = {2: row(2, "Remote two")}
    listing = fake.__call__

    def without_two(req, *, timeout):
        if urlsplit(req.full_url).path == f"/repos/{REPO}/issues":
            return Page([])
        return listing(req, timeout=timeout)

    monkeypatch.setattr(upstream_github, "urlopen", without_two)
    assert pull.run_pull(args(setup, resolve="theirs")) == 0
    assert "t0002 Remote two" in setup.read_text()
    assert githubsync.read_sync_state(setup, REPO)["pending"] == []


def test_batch_push_resumes_after_a_partial_failure(setup, monkeypatch, capsys):
    setup.write_text(
        TEXT.replace("t0001 One ", "t0001 One local ")
        .replace("t0002 Two ", "t0002 Two local ")
        .replace("t0003 Three ", "t0003 Three local ")
    )
    fake = FakeGitHub([row(1, "One", state="closed", reason="completed"), row(2, "Two"), row(3, "Three")])
    monkeypatch.setattr(upstream_github, "urlopen", fake)
    assert push.run_push(args(setup)) == 1
    out = capsys.readouterr().out
    assert "t0001 → #1: failed: changed on GitHub (state)" in out
    assert fake.patches == [(2, {"title": "Two local"})]
    assert push.run_push(args(setup)) == 1
    assert fake.patches == [(2, {"title": "Two local"})]


def test_status_is_offline(setup, monkeypatch, capsys):
    setup.write_text(TEXT.replace("t0001 One ", "t0001 One local "))
    githubsync.write_base(REPO, 2, fields("Two"), fields("Two remote"))

    def offline(req, *, timeout):
        raise AssertionError("status must not use the network")

    monkeypatch.setattr(upstream_github, "urlopen", offline)
    assert status.run_status(argparse.Namespace(file=setup)) == 0
    out = capsys.readouterr().out
    assert "electorama/awt (state=open label=bug); last pull: 2026-12-01T00:00:00Z" in out
    assert "t0001    #1      ahead (title)" in out
    assert "t0002    #2      behind (title)" in out
    assert "t0003    #3      excluded" in out


def test_archived_links_are_reported_not_written(setup, monkeypatch, capsys):
    archive = setup.with_name("tasks.org_archive")
    archive.write_text("* Tasks\n** DONE t0005 Old\n:PROPERTIES:\n:GH_ISSUE: electorama/awt#5\n:END:\n")
    before = archive.read_text()
    monkeypatch.setattr(upstream_github, "urlopen", FakeGitHub([row(5, "Old", )]))
    assert pull.run_pull(args(setup)) == 0
    assert "#5 changed on GitHub; its task t0005 is archived" in capsys.readouterr().out
    assert archive.read_text() == before and "t0005" not in setup.read_text()


def test_dry_run_writes_nothing(setup, monkeypatch):
    monkeypatch.setattr(upstream_github, "urlopen", FakeGitHub([row(1, "One renamed"), row(7, "Seven")]))
    state = githubsync.read_sync_state(setup, REPO)
    assert pull.run_pull(args(setup, dry_run=True)) == 0
    assert setup.read_text() == TEXT
    assert githubsync.read_sync_state(setup, REPO) == state


def test_batch_needs_a_scope(tmp_path, capsys):
    path = tmp_path / "tasks.org"
    path.write_text("* Tasks\n")
    assert pull.run_pull(args(path)) == 1
    assert "#+ORTASK_GITHUB" in capsys.readouterr().err


def test_scope_line_round_trips():
    scope = githubsync.Scope(REPO, "open", ("needs review", "bug"), "robla")
    line = githubsync.scope_line(scope)
    assert line == "#+ORTASK_GITHUB: electorama/awt state=open label='needs review' label=bug assignee=robla"
    assert githubsync.parse_scope(line + "\n") == scope
    with pytest.raises(githubsync.SyncError):
        githubsync.parse_scope("#+ORTASK_GITHUB: electorama/awt colour=blue\n")
