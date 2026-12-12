"""Single-issue GitHub pull and push (t0060.3) against a fake GitHub."""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
from urllib.parse import urlsplit

import pytest

import ortask
from ortask_cmds import pull, push
from ortasklib import comments, githubsync, upstream_github

REPO = "electorama/awt"
TASK = """* Tasks
** TODO t0012 Crash on save  :bug:
:PROPERTIES:
:GH_ISSUE: electorama/awt#12
:END:

: First line
:
: Last line
*** TODO t0012.1 Local subtask
"""
BASE = {
    "title": "Crash on save",
    "state": "open",
    "description": "First line\n\nLast line",
    "labels": ["bug"],
}


class Page(io.BytesIO):
    def __init__(self, item):
        super().__init__(json.dumps(item).encode())
        self.headers = {"Link": ""}


def remote_issue(**changes):
    row = {
        "number": 12,
        "title": "Crash on save",
        "state": "open",
        "state_reason": None,
        "body": "First line\r\n\r\nLast line",
        "labels": [{"name": "bug"}, {"name": "needs review"}],
        "comments": 0,
        "user": {"login": "octocat"},
        "created_at": "2026-11-03T17:15:00Z",
    }
    row.update(changes)
    return row


class FakeGitHub:
    def __init__(self, issue, comments=()):
        self.issue = issue
        self.comments = list(comments)
        self.patches = []

    def __call__(self, req, *, timeout):
        path = urlsplit(req.full_url).path
        if req.get_method() == "PATCH":
            assert req.headers["Authorization"] == "Bearer secret"
            changes = json.loads(req.data)
            self.patches.append(changes)
            self.issue = dict(self.issue, **{
                key: value for key, value in changes.items() if key != "labels"
            })
            if "labels" in changes:
                self.issue["labels"] = [{"name": name} for name in changes["labels"]]
            return Page(self.issue)
        if path == f"/repos/{REPO}/issues/12":
            return Page(self.issue)
        assert path == f"/repos/{REPO}/issues/12/comments"
        return Page(self.comments)


@pytest.fixture
def synced(tmp_path, monkeypatch, pacific):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    path = tmp_path / "tasks.org"
    path.write_text(TASK)
    githubsync.write_base(REPO, 12, BASE)
    return path


def run(command, path, **options):
    args = argparse.Namespace(file=path, id="t0012", dry_run=False, resolve=None)
    for key, value in options.items():
        setattr(args, key, value)
    return command(args)


def base():
    return json.loads(githubsync.base_path(REPO, 12).read_text())["fields"]


def test_linked_task_reads_the_four_fields(synced):
    task = githubsync.linked_task(TASK, "t0012")
    assert (task.repository, task.number) == (REPO, 12)
    assert task.fields == BASE


def test_description_round_trips_through_the_fixed_width_block():
    body = "# Heading\r\n\r\nTrailing space  \n* not a heading\n:END:\n"
    block = githubsync.literal(body)
    assert block == [": # Heading", ":", ": Trailing space  ", ": * not a heading", ": :END:"]
    text = TASK.replace(": First line\n:\n: Last line\n", "\n".join(block) + "\n")
    assert githubsync.linked_task(text, "t0012").fields["description"] == (
        githubsync.normalize_body(body)
    )


def test_pull_applies_remote_changes_and_comments(synced, monkeypatch, capsys):
    note = {
        "id": 77,
        "issue_url": f"https://api.github.com/repos/{REPO}/issues/12",
        "html_url": f"https://github.com/{REPO}/issues/12#issuecomment-77",
        "user": {"login": "hubot"},
        "created_at": "2026-11-04T18:02:00Z",
        "body": "Fixed upstream",
    }
    fake = FakeGitHub(remote_issue(
        title="Crash on save :x:",
        state="closed",
        state_reason="completed",
        body="New description",
        labels=[{"name": "bug"}, {"name": "regression"}],
        comments=1,
    ), [note])
    monkeypatch.setattr(upstream_github, "urlopen", fake)
    assert run(pull.run_pull, synced) == 0
    text = synced.read_text()
    assert "** DONE t0012 Crash on save :x:\u200b  :bug:regression:" in text
    assert ": New description\n*** Comments\n**** hubot [2026-11-04 Wed 10:02]" in text
    assert ":SOURCE_ID: 77" in text and "*** TODO t0012.1 Local subtask" in text
    assert base()["state"] == "completed"
    # A second pull is up to date and does not repeat the comment.
    assert run(pull.run_pull, synced) == 0
    assert "up to date" in capsys.readouterr().out
    assert len(comments.task_comments(synced.read_text(), "t0012")) == 1


def test_pull_leaves_local_changes_pending_and_push_sends_only_them(synced, monkeypatch):
    synced.write_text(TASK.replace("Crash on save  :bug:", "Crash when saving  :bug:"))
    fake = FakeGitHub(remote_issue())
    monkeypatch.setattr(upstream_github, "urlopen", fake)
    before = synced.read_text()
    assert run(pull.run_pull, synced) == 0
    assert synced.read_text() == before
    monkeypatch.setenv("GH_TOKEN", "secret")
    assert run(push.run_push, synced) == 0
    assert fake.patches == [{"title": "Crash when saving"}]
    assert base()["title"] == "Crash when saving"


def test_push_keeps_labels_that_cannot_be_tags_and_maps_state(synced, monkeypatch):
    synced.write_text(TASK.replace("** TODO t0012 Crash on save  :bug:", "** MOOT t0012 Crash on save  :bug:wontfix:"))
    fake = FakeGitHub(remote_issue())
    monkeypatch.setattr(upstream_github, "urlopen", fake)
    monkeypatch.setenv("GH_TOKEN", "secret")
    assert run(push.run_push, synced) == 0
    assert fake.patches == [{
        "state": "closed",
        "state_reason": "not_planned",
        "labels": ["bug", "wontfix", "needs review"],
    }]


def test_conflict_writes_nothing_until_resolved(synced, monkeypatch, capsys):
    local = TASK.replace("Crash on save  :bug:", "Local title  :bug:")
    synced.write_text(local)
    monkeypatch.setattr(upstream_github, "urlopen", FakeGitHub(remote_issue(title="Remote title")))
    assert run(pull.run_pull, synced) == 2
    out = capsys.readouterr().out
    assert "conflict in title" in out and "'Remote title'" in out
    assert synced.read_text() == local and base() == BASE

    assert run(pull.run_pull, synced, resolve="ours") == 0
    assert synced.read_text() == local and base()["title"] == "Remote title"

    synced.write_text(local)
    githubsync.write_base(REPO, 12, BASE)
    assert run(pull.run_pull, synced, resolve="theirs") == 0
    assert "** TODO t0012 Remote title  :bug:" in synced.read_text()


def test_push_refuses_when_github_changed_since_the_base(synced, monkeypatch, capsys):
    synced.write_text(TASK.replace("Crash on save  :bug:", "Local title  :bug:"))
    fake = FakeGitHub(remote_issue(state="closed", state_reason="completed"))
    monkeypatch.setattr(upstream_github, "urlopen", fake)
    monkeypatch.setenv("GH_TOKEN", "secret")
    assert run(push.run_push, synced) == 1
    assert "changed on GitHub (state)" in capsys.readouterr().err
    assert fake.patches == []


def test_push_needs_credentials(synced, monkeypatch, capsys):
    synced.write_text(TASK.replace("Crash on save  :bug:", "Local title  :bug:"))
    monkeypatch.setattr(upstream_github, "urlopen", FakeGitHub(remote_issue()))
    monkeypatch.setattr(upstream_github.shutil, "which", lambda name: None)
    assert run(push.run_push, synced) == 1
    assert "GH_TOKEN" in capsys.readouterr().err


def test_dry_runs_write_nothing(synced, monkeypatch):
    fake = FakeGitHub(remote_issue(title="Remote title"))
    monkeypatch.setattr(upstream_github, "urlopen", fake)
    assert run(pull.run_pull, synced, dry_run=True) == 0
    assert synced.read_text() == TASK and base() == BASE


def test_missing_base_makes_differences_conflicts(synced, monkeypatch):
    githubsync.base_path(REPO, 12).unlink()
    monkeypatch.setattr(upstream_github, "urlopen", FakeGitHub(remote_issue(title="Remote title")))
    assert run(pull.run_pull, synced) == 2
    monkeypatch.setenv("GH_TOKEN", "secret")
    assert run(push.run_push, synced) == 1


def test_unlinked_task_is_refused(tmp_path, capsys):
    path = tmp_path / "tasks.org"
    path.write_text("* Tasks\n** TODO t0001 Local only\n")
    assert run(pull.run_pull, path, id="t0001") == 1
    assert "not linked" in capsys.readouterr().err


def test_pull_after_import_seeds_the_base_from_the_snapshot(tmp_path, monkeypatch, capsys, pacific):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin",
                    "git@github.com:electorama/awt.git"], check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("ORTASK_FILE", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    row = remote_issue(title="Ends like :tag:")

    def request(req, *, timeout):
        path = urlsplit(req.full_url).path
        return Page([row] if path == f"/repos/{REPO}/issues" else row)

    monkeypatch.setattr(upstream_github, "urlopen", request)
    monkeypatch.setattr(sys, "argv", ["ortask.py", "import"])
    assert ortask.main() == 0
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", ["ortask.py", "pull", "t0012"])
    assert ortask.main() == 0
    assert "up to date" in capsys.readouterr().out
