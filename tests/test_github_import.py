"""GitHub import through the CLI with temporary files and paginated API fixtures."""

from __future__ import annotations

from hashlib import sha256
import io
import json
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

import ortask
from ortasklib import core, upstream_github


class Page(io.BytesIO):
    def __init__(self, items, link=""):
        super().__init__(json.dumps(items).encode())
        self.headers = {"Link": link}


def issue(number, title="Example", *, state="open", state_reason=None, body=None):
    return {
        "number": number,
        "title": title,
        "state": state,
        "state_reason": state_reason,
        "body": body,
    }


@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name, url in [
        ("dreamhost", "git@example.test:repo"),
        ("github", "git@github.com:electorama/awt.git"),
    ]:
        subprocess.run(["git", "-C", str(tmp_path), "remote", "add", name, url], check=True)
    (tmp_path / "nested").mkdir()
    monkeypatch.chdir(tmp_path / "nested")
    monkeypatch.delenv("ORTASK_FILE", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path


def test_import_from_github_remote(project, monkeypatch, capsys):
    # Preview and import all API pages without merging into the existing Org files.
    existing = project / "TODO.org"
    existing.write_text("* TODO Local prose\n")
    (project / "tasks.org_archive").write_text("* Tasks\n** DONE t0006 Archived\n")
    body = "* TODO Fake heading\n:END:\n#+END_EXAMPLE\n"
    calls = []

    def request(req, *, timeout):
        url = urlsplit(req.full_url)
        calls.append(url.path)
        if url.path == "/repositories/12/issues":
            return Page([issue(123, "Example :label:", body=body), issue(10000)])
        assert url.path == "/repos/electorama/awt/issues"
        assert parse_qs(url.query) == {
            "state": ["all"], "per_page": ["100"], "labels": ["needs review"], "assignee": ["robla"],
        }
        return Page([
            issue(1),
            issue(6, state="closed", state_reason="not_planned"),
            dict(issue(7), pull_request={}),
        ], '<https://api.github.com/repositories/12/issues?page=2>; rel="next"')

    monkeypatch.setattr(upstream_github, "urlopen", request)
    argv = ["ortask.py", "import", "--state", "all", "--label", "needs review", "--assignee", "robla"]
    monkeypatch.setattr(sys, "argv", [*argv, "--dry-run"])
    assert ortask.main() == 0
    assert "#6 → t0002" in capsys.readouterr().out
    assert not (project / "tasks.org").exists()
    assert not (project / "state").exists()

    monkeypatch.setattr(sys, "argv", argv)
    assert ortask.main() == 0
    text = (project / "tasks.org").read_text()
    assert [(item.id, item.state, item.tags) for item in core.parse_org(text)] == [
        ("t0001", "TODO", None), ("t0002", "MOOT", None),
        ("t0003", "TODO", None), ("t0123", "TODO", None),
    ]
    assert ":GH_ISSUE: electorama/awt#123" in text
    assert ":GH_URL: https://github.com/electorama/awt/issues/123" in text
    assert ": * TODO Fake heading\n: :END:\n: #+END_EXAMPLE\n" in text
    assert existing.read_text() == "* TODO Local prose\n"
    snapshot, = (project / "state" / "ortask" / "imports").glob("*.json")
    assert snapshot.stem == sha256(snapshot.read_bytes()).hexdigest()
    assert f"#+ORTASK_IMPORT_BASE: {snapshot.stem}" in text
    assert json.loads(snapshot.read_text())["issues"][2]["body"] == body
    assert len(calls) == 4

    assert ortask.main() == 1
    assert "destination already exists" in capsys.readouterr().err
    assert (project / "tasks.org").read_text() == text
    assert len(calls) == 4


def test_failed_page_leaves_no_import(project, monkeypatch, capsys):
    # An upstream error after a successful first page leaves no task file or snapshot.
    def request(req, *, timeout):
        if urlsplit(req.full_url).path == "/repositories/12/issues":
            raise HTTPError(req.full_url, 503, "Unavailable", {}, None)
        return Page([issue(1)], '<https://api.github.com/repositories/12/issues?page=2>; rel="next"')

    monkeypatch.setattr(upstream_github, "urlopen", request)
    monkeypatch.setattr(sys, "argv", [
        "ortask.py", "import", "https://github.com/electorama/awt/issues",
    ])
    assert ortask.main() == 1
    assert "HTTP 503" in capsys.readouterr().err
    assert not (project / "tasks.org").exists()
    assert not (project / "state").exists()


def test_import_cannot_replace_file_created_during_fetch(project, monkeypatch, capsys):
    # The destination is still protected if it appears after the early existence check.
    destination = project / "tasks.org"

    def request(req, *, timeout):
        destination.write_text("concurrent content\n")
        return Page([])

    monkeypatch.setattr(upstream_github, "urlopen", request)
    monkeypatch.setattr(sys, "argv", ["ortask.py", "--file", str(destination), "import"])
    assert ortask.main() == 1
    assert "File exists" in capsys.readouterr().err
    assert destination.read_text() == "concurrent content\n"
    assert not list(project.glob("tmp*"))
