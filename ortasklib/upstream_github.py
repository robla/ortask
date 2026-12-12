"""Read public issues from github.com."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
import shutil
import subprocess
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


_REPOSITORY = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")


class GitHubError(ValueError):
    """An invalid GitHub source or a failed issue request."""


@dataclass(frozen=True)
class Issue:
    number: int
    title: str
    state: str
    state_reason: str | None
    body: str
    author: str | None = None
    created_at: str | None = None
    comments: int = 0
    labels: tuple[str, ...] = ()
    assignees: tuple[str, ...] = ()
    updated_at: str | None = None


@dataclass(frozen=True)
class Comment:
    id: int
    issue_number: int
    author: str
    created_at: str
    url: str
    body: str


def repository_name(source: str) -> str:
    """Normalize an owner/repo, GitHub URL, or standard Git SSH remote."""
    if source.startswith("git@github.com:"):
        source = source.removeprefix("git@github.com:")
    elif "://" in source:
        url = urlsplit(source)
        if url.scheme not in {"https", "http", "ssh", "git"} or url.hostname != "github.com":
            raise GitHubError("expected a github.com repository")
        source = url.path.strip("/")
    source = source.rstrip("/").removesuffix("/issues").removesuffix(".git")
    if not _REPOSITORY.fullmatch(source) or source.rsplit("/", 1)[1] in {".", ".."}:
        raise GitHubError("expected a GitHub repository such as owner/repo")
    return source.lower()


def fetch_issues(
    repository: str, *, state: str, labels: list[str] = (), assignee: str | None = None,
    since: str | None = None,
) -> list[Issue]:
    """Read every matching issue page. The REST list also includes pull requests.

    ``since`` limits the list to issues updated at or after that UTC time.
    """
    filters = {"state": state, "per_page": "100"}
    if since:
        filters["since"] = since
    if labels:
        filters["labels"] = ",".join(labels)
    if assignee:
        filters["assignee"] = assignee
    issues: dict[int, Issue] = {}
    for row in _rows(repository, "issues", filters):
        if "pull_request" in row:
            continue
        issue = _parse_issue(row)
        issues[issue.number] = issue
    return sorted(issues.values(), key=lambda issue: issue.number)


def fetch_issue(repository: str, number: int) -> Issue:
    """Read one issue directly."""
    row = _request(f"https://api.github.com/repos/{repository}/issues/{number}", repository)
    if not isinstance(row, dict) or "pull_request" in row:
        raise GitHubError(f"{repository}#{number} is not an issue")
    return _parse_issue(row)


def fetch_issue_comments(repository: str, number: int) -> list[Comment]:
    """Read one issue's comments, oldest first."""
    comments = [
        _parse_comment(row)
        for row in _rows(repository, f"issues/{number}/comments", {"per_page": "100"})
    ]
    return sorted(comments, key=lambda comment: (comment.created_at, comment.id))


def update_issue(repository: str, number: int, changes: dict) -> Issue:
    """PATCH the given fields and return the issue as GitHub now has it."""
    token = auth_token()
    if not token:
        raise GitHubError("push needs GH_TOKEN, GITHUB_TOKEN, or a logged-in gh CLI")
    row = _request(
        f"https://api.github.com/repos/{repository}/issues/{number}",
        repository,
        method="PATCH",
        data=json.dumps(changes).encode(),
        token=token,
    )
    if not isinstance(row, dict):
        raise GitHubError("GitHub returned an invalid issue")
    return _parse_issue(row)


def auth_token(*, use_gh: bool = True) -> str | None:
    """``GH_TOKEN`` or ``GITHUB_TOKEN``, else ``gh auth token`` when installed."""
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    if use_gh and shutil.which("gh"):
        result = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    return None


def _headers(token: str | None = None) -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ortask"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _request(url, repository, *, method="GET", data=None, token=None):
    if token is None and method == "GET":
        token = auth_token(use_gh=False)
    request = Request(url, data=data, method=method, headers=_headers(token))
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        detail = " (public repository required)" if exc.code == 404 and not token else ""
        raise GitHubError(f"GitHub returned HTTP {exc.code} for {repository}{detail}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GitHubError(f"could not reach {repository}: {exc}") from exc


def fetch_comments(repository: str) -> list[Comment]:
    """Read every issue comment in the repository, oldest first, in few requests."""
    comments = [
        _parse_comment(row)
        for row in _rows(repository, "issues/comments", {"per_page": "100"})
    ]
    return sorted(comments, key=lambda comment: (comment.created_at, comment.id))


def _rows(repository: str, path: str, filters: dict[str, str]):
    """Yield each object from every page of one repository listing."""
    url = f"https://api.github.com/repos/{repository}/{path}?{urlencode(filters)}"
    what = "comment" if path.endswith("comments") else "issue"
    seen: set[str] = set()
    try:
        while url:
            if url in seen:
                raise GitHubError(f"GitHub returned a repeated {what} page")
            seen.add(url)
            request = Request(url, headers=_headers(auth_token(use_gh=False)))
            with urlopen(request, timeout=30) as response:
                page = json.load(response)
                link = response.headers.get("Link", "")
            if not isinstance(page, list):
                raise GitHubError(f"GitHub returned an invalid {what} page")
            for row in page:
                if not isinstance(row, dict):
                    raise GitHubError(f"GitHub returned an invalid {what}")
                yield row
            next_page = re.search(r'<([^>]+)>;\s*rel="next"', link)
            url = next_page[1] if next_page else ""
            # GitHub can use /repositories/<id>/... in pagination links.
            if url and not re.fullmatch(
                r"https://api\.github\.com/(?:repos/[\w.-]+/[\w.-]+|repositories/\d+)/"
                + re.escape(path) + r"\?[^#]+",
                url,
            ):
                raise GitHubError(f"GitHub returned an invalid next {what} page")
    except HTTPError as exc:
        detail = " (public repository required)" if exc.code == 404 else ""
        raise GitHubError(f"GitHub returned HTTP {exc.code} for {repository}{detail}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GitHubError(f"could not read {what}s for {repository}: {exc}") from exc


def _login(row: dict) -> str:
    user = row.get("user")
    login = user.get("login") if isinstance(user, dict) else None
    return login if isinstance(login, str) and login else "ghost"


def _parse_issue(row: dict) -> Issue:
    number, title, state = row.get("number"), row.get("title"), row.get("state")
    reason, body = row.get("state_reason"), row.get("body")
    if (
        type(number) is not int or number < 1
        or not isinstance(title, str) or state not in ("open", "closed")
        or (reason is not None and not isinstance(reason, str))
        or (body is not None and not isinstance(body, str))
    ):
        raise GitHubError("GitHub returned an invalid issue")
    created, count = row.get("created_at"), row.get("comments", 0)
    if (created is not None and not isinstance(created, str)) or type(count) is not int:
        raise GitHubError("GitHub returned an invalid issue")
    author = _login(row) if "user" in row else None
    labels = []
    for label in row.get("labels") or []:
        name = label.get("name") if isinstance(label, dict) else label
        if not isinstance(name, str):
            raise GitHubError("GitHub returned an invalid issue")
        labels.append(name)
    assignees = tuple(
        user["login"] for user in row.get("assignees") or []
        if isinstance(user, dict) and isinstance(user.get("login"), str)
    )
    updated = row.get("updated_at") if isinstance(row.get("updated_at"), str) else None
    return Issue(
        number, title, state, reason, body or "", author, created, count,
        tuple(labels), assignees, updated,
    )


def _parse_comment(row: dict) -> Comment:
    ident, created, url, body = row.get("id"), row.get("created_at"), row.get("html_url"), row.get("body")
    issue_url = row.get("issue_url")
    number = re.search(r"/issues/(\d+)$", issue_url) if isinstance(issue_url, str) else None
    if (
        type(ident) is not int or number is None
        or not isinstance(created, str) or not isinstance(url, str)
        or (body is not None and not isinstance(body, str))
    ):
        raise GitHubError("GitHub returned an invalid comment")
    return Comment(ident, int(number[1]), _login(row), created, url, body or "")
