"""Read public issues from github.com."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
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
    repository: str, *, state: str, labels: list[str], assignee: str | None,
) -> list[Issue]:
    """Read every matching issue page. The REST list also includes pull requests."""
    filters = {"state": state, "per_page": "100"}
    if labels:
        filters["labels"] = ",".join(labels)
    if assignee:
        filters["assignee"] = assignee
    endpoint = f"https://api.github.com/repos/{repository}/issues"
    url = f"{endpoint}?{urlencode(filters)}"
    seen: set[str] = set()
    issues: dict[int, Issue] = {}
    try:
        while url:
            if url in seen:
                raise GitHubError("GitHub returned a repeated issue page")
            seen.add(url)
            request = Request(url, headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "ortask",
            })
            with urlopen(request, timeout=30) as response:
                page = json.load(response)
                link = response.headers.get("Link", "")
            if not isinstance(page, list):
                raise GitHubError("GitHub returned an invalid issue page")
            for row in page:
                if not isinstance(row, dict):
                    raise GitHubError("GitHub returned an invalid issue")
                if "pull_request" in row:
                    continue
                issue = _parse_issue(row)
                issues[issue.number] = issue
            next_page = re.search(r'<([^>]+)>;\s*rel="next"', link)
            url = next_page[1] if next_page else ""
            # GitHub can use /repositories/<id>/issues in pagination links.
            if url and not re.fullmatch(
                r"https://api\.github\.com/(?:repos/[\w.-]+/[\w.-]+|repositories/\d+)/issues\?[^#]+",
                url,
            ):
                raise GitHubError("GitHub returned an invalid next issue page")
    except HTTPError as exc:
        detail = " (public repository required)" if exc.code == 404 else ""
        raise GitHubError(f"GitHub returned HTTP {exc.code} for {repository}{detail}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GitHubError(f"could not read issues for {repository}: {exc}") from exc
    return sorted(issues.values(), key=lambda issue: issue.number)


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
    return Issue(number, title, state, reason, body or "")
