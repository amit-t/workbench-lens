"""Read-only GitHub REST client for Workbench Lens."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

GITHUB_API = "https://api.github.com"


class GitHubClientProtocol(Protocol):
    def list_org_repos(self, org: str) -> list[dict[str, Any]]: ...

    def list_repo_directory(self, org: str, repo: str, path: str, ref: str | None = None) -> list[dict[str, Any]]: ...

    def get_repo_text(self, org: str, repo: str, path: str, ref: str | None = None) -> str | None: ...

    def list_pull_requests(self, owner: str, repo: str, since: datetime | None = None) -> list[dict[str, Any]]: ...


@dataclass(slots=True)
class ApiUsage:
    repo_list_requests: int = 0
    contents_requests: int = 0
    contents_directory_requests: int = 0
    contents_missing: int = 0
    contents_errors: int = 0
    graphql_requests: int = 0
    pr_list_requests: int = 0
    pr_list_errors: int = 0

    def to_json(self) -> dict[str, int]:
        return {
            "repo_list_requests": self.repo_list_requests,
            "contents_requests": self.contents_requests,
            "contents_directory_requests": self.contents_directory_requests,
            "contents_missing": self.contents_missing,
            "contents_errors": self.contents_errors,
            "graphql_requests": self.graphql_requests,
            "pr_list_requests": self.pr_list_requests,
            "pr_list_errors": self.pr_list_errors,
        }


@dataclass(slots=True)
class GitHubRestClient:
    token: str | None = None
    api_url: str = GITHUB_API
    timeout: int = 30
    usage: ApiUsage = field(default_factory=ApiUsage)

    def __post_init__(self) -> None:
        if self.token is None:
            self.token = discover_token()

    def list_org_repos(self, org: str) -> list[dict[str, Any]]:
        repos: list[dict[str, Any]] = []
        page = 1
        while True:
            params = urllib.parse.urlencode({"per_page": 100, "page": page, "type": "all"})
            url = f"{self.api_url}/orgs/{urllib.parse.quote(org)}/repos?{params}"
            self.usage.repo_list_requests += 1
            data = self._request_json(url)
            if not isinstance(data, list):
                raise GitHubError("GitHub repo listing returned non-list response")
            repos.extend(data)
            if len(data) < 100:
                break
            page += 1
        return repos

    def list_repo_directory(self, org: str, repo: str, path: str, ref: str | None = None) -> list[dict[str, Any]]:
        quoted_path = "/".join(urllib.parse.quote(part) for part in path.strip("/").split("/") if part)
        url = f"{self.api_url}/repos/{urllib.parse.quote(org)}/{urllib.parse.quote(repo)}/contents/{quoted_path}"
        if ref:
            url = f"{url}?{urllib.parse.urlencode({'ref': ref})}"
        self.usage.contents_directory_requests += 1
        self.usage.contents_requests += 1
        try:
            data = self._request_json(url)
        except GitHubNotFound:
            self.usage.contents_missing += 1
            return []
        if isinstance(data, dict):
            if data.get("type") in {"file", "dir"} and data.get("path"):
                return [{"path": str(data["path"]), "type": str(data.get("type")), "name": str(data.get("name") or "")}]
            self.usage.contents_errors += 1
            raise GitHubError(f"contents response for {repo}/{path} is not a directory listing")
        if not isinstance(data, list):
            self.usage.contents_errors += 1
            raise GitHubError(f"contents response for {repo}/{path} is not a directory listing")
        entries: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict) or not item.get("path") or not item.get("type"):
                continue
            entries.append(
                {
                    "path": str(item["path"]),
                    "type": str(item["type"]),
                    "name": str(item.get("name") or ""),
                }
            )
        return entries

    def get_repo_text(self, org: str, repo: str, path: str, ref: str | None = None) -> str | None:
        quoted_path = "/".join(urllib.parse.quote(part) for part in path.split("/"))
        url = f"{self.api_url}/repos/{urllib.parse.quote(org)}/{urllib.parse.quote(repo)}/contents/{quoted_path}"
        if ref:
            url = f"{url}?{urllib.parse.urlencode({'ref': ref})}"
        self.usage.contents_requests += 1
        try:
            data = self._request_json(url)
        except GitHubNotFound:
            self.usage.contents_missing += 1
            return None
        if not isinstance(data, dict):
            self.usage.contents_errors += 1
            raise GitHubError(f"contents response for {repo}/{path} is not an object")
        if data.get("type") != "file":
            self.usage.contents_missing += 1
            return None
        content = data.get("content")
        encoding = data.get("encoding")
        if not isinstance(content, str) or encoding != "base64":
            self.usage.contents_errors += 1
            raise GitHubError(f"contents response for {repo}/{path} is not base64 file content")
        try:
            return base64.b64decode(content, validate=False).decode("utf-8")
        except (UnicodeDecodeError, ValueError) as exc:
            self.usage.contents_errors += 1
            raise GitHubError(f"contents response for {repo}/{path} could not be decoded") from exc

    def list_pull_requests(self, owner: str, repo: str, since: datetime | None = None) -> list[dict[str, Any]]:
        """List pull requests for one repository through GitHub GraphQL.

        Results are ordered by ``updatedAt`` descending. For rolling windows the
        caller still performs exact inclusion filtering, but this method stops
        pagination once updated timestamps are older than ``since``.
        """

        prs: list[dict[str, Any]] = []
        after: str | None = None
        while True:
            self.usage.pr_list_requests += 1
            data = self._request_graphql(_PULL_REQUESTS_QUERY, {"owner": owner, "name": repo, "after": after})
            repository = data.get("repository") if isinstance(data, dict) else None
            if repository is None:
                self.usage.pr_list_errors += 1
                raise GitHubNotFound(f"GitHub repository not found: {owner}/{repo}")
            if not isinstance(repository, dict):
                self.usage.pr_list_errors += 1
                raise GitHubError(f"GitHub repository response for {owner}/{repo} is not an object")
            pull_requests = repository.get("pullRequests")
            if not isinstance(pull_requests, dict):
                self.usage.pr_list_errors += 1
                raise GitHubError(f"GitHub pullRequests response for {owner}/{repo} is not an object")
            nodes = pull_requests.get("nodes")
            if not isinstance(nodes, list):
                self.usage.pr_list_errors += 1
                raise GitHubError(f"GitHub pullRequests nodes for {owner}/{repo} is not a list")

            normalized_page = [_normalize_pull_request(node) for node in nodes if isinstance(node, dict)]
            prs.extend(normalized_page)

            page_info = pull_requests.get("pageInfo") if isinstance(pull_requests.get("pageInfo"), dict) else {}
            has_next_page = bool(page_info.get("hasNextPage"))
            after = page_info.get("endCursor") if isinstance(page_info.get("endCursor"), str) else None

            if since and normalized_page:
                oldest_updated = min((_parse_graphql_datetime(pr.get("updated_at")) for pr in normalized_page), default=None)
                if oldest_updated and oldest_updated < since:
                    break
            if not has_next_page or not after:
                break
        return prs

    def _request_json(self, url: str) -> Any:
        request = urllib.request.Request(url, headers=self._headers())
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise GitHubNotFound("GitHub resource not found") from exc
            message = _safe_http_error_message(exc)
            raise GitHubError(message) from exc
        except urllib.error.URLError as exc:
            raise GitHubError(_redact(f"GitHub request failed: {exc.reason}", self.token)) from exc
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise GitHubError("GitHub response was not valid JSON") from exc

    def _request_graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
        request = urllib.request.Request(
            f"{self.api_url.rstrip('/')}/graphql",
            data=body,
            headers={**self._headers(), "Content-Type": "application/json"},
            method="POST",
        )
        self.usage.graphql_requests += 1
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                response_body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise GitHubNotFound("GitHub GraphQL resource not found") from exc
            message = _safe_http_error_message(exc)
            raise GitHubError(message) from exc
        except urllib.error.URLError as exc:
            raise GitHubError(_redact(f"GitHub GraphQL request failed: {exc.reason}", self.token)) from exc
        try:
            payload = json.loads(response_body)
        except json.JSONDecodeError as exc:
            raise GitHubError("GitHub GraphQL response was not valid JSON") from exc
        if not isinstance(payload, dict):
            raise GitHubError("GitHub GraphQL response was not an object")
        errors = payload.get("errors")
        if errors:
            if _graphql_has_not_found(errors):
                raise GitHubNotFound("GitHub GraphQL resource not found")
            safe_errors = _safe_graphql_errors(errors)
            raise GitHubError(f"GitHub GraphQL returned errors: {safe_errors}")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise GitHubError("GitHub GraphQL response missing data object")
        return data

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "workbench-lens/0.1",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers


class GitHubError(RuntimeError):
    """GitHub client failure with token-redacted message."""


class GitHubNotFound(GitHubError):
    """GitHub resource was not found."""


def discover_token(env: dict[str, str] | None = None) -> str | None:
    env_map = os.environ if env is None else env
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        token = env_map.get(name)
        if token:
            return token.strip()
    try:
        completed = subprocess.run(
            ["gh", "auth", "token"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    token = completed.stdout.strip()
    return token or None


def _safe_http_error_message(exc: urllib.error.HTTPError) -> str:
    status = getattr(exc, "status", exc.code)
    reason = getattr(exc, "reason", None) or getattr(exc, "msg", "HTTP error")
    return f"GitHub request failed with HTTP {status}: {reason}"


def _redact(message: str, token: str | None) -> str:
    if token:
        return message.replace(token, "[REDACTED]")
    return message


_PULL_REQUESTS_QUERY = """
query WorkbenchLensPullRequests($owner: String!, $name: String!, $after: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(first: 100, after: $after, orderBy: {field: UPDATED_AT, direction: DESC}, states: [OPEN, CLOSED, MERGED]) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        number
        title
        url
        state
        baseRefName
        headRefName
        createdAt
        updatedAt
        mergedAt
        closedAt
        bodyText
        author {
          login
          __typename
        }
        mergeCommit {
          oid
        }
        labels(first: 50) {
          nodes {
            name
          }
        }
        reviews(first: 1) {
          totalCount
        }
        reviewRequests(first: 1) {
          totalCount
        }
        commits(first: 20) {
          nodes {
            commit {
              message
              author {
                name
                email
                user {
                  login
                  __typename
                }
              }
            }
          }
        }
      }
    }
  }
}
"""


def _normalize_pull_request(node: dict[str, Any]) -> dict[str, Any]:
    author = node.get("author") if isinstance(node.get("author"), dict) else {}
    merge_commit = node.get("mergeCommit") if isinstance(node.get("mergeCommit"), dict) else {}
    labels = node.get("labels") if isinstance(node.get("labels"), dict) else {}
    reviews = node.get("reviews") if isinstance(node.get("reviews"), dict) else {}
    review_requests = node.get("reviewRequests") if isinstance(node.get("reviewRequests"), dict) else {}
    commits = node.get("commits") if isinstance(node.get("commits"), dict) else {}
    return {
        "number": node.get("number"),
        "title": node.get("title") or "",
        "url": node.get("url"),
        "state": node.get("state"),
        "base_branch": node.get("baseRefName"),
        "head_branch": node.get("headRefName"),
        "created_at": node.get("createdAt"),
        "updated_at": node.get("updatedAt"),
        "merged_at": node.get("mergedAt"),
        "closed_at": node.get("closedAt"),
        "body": node.get("bodyText") or "",
        "author": {
            "login": author.get("login"),
            "type": author.get("__typename"),
        },
        "merge_commit_sha": merge_commit.get("oid"),
        "labels": _normalize_label_nodes(labels.get("nodes")),
        "review_count": _safe_int(reviews.get("totalCount")),
        "requested_review_count": _safe_int(review_requests.get("totalCount")),
        "commits": _normalize_commit_nodes(commits.get("nodes")),
    }


def _normalize_label_nodes(nodes: Any) -> list[str]:
    if not isinstance(nodes, list):
        return []
    labels: list[str] = []
    for node in nodes:
        if isinstance(node, dict) and node.get("name"):
            labels.append(str(node["name"]))
    return labels


def _normalize_commit_nodes(nodes: Any) -> list[dict[str, Any]]:
    if not isinstance(nodes, list):
        return []
    commits: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        commit = node.get("commit") if isinstance(node.get("commit"), dict) else {}
        author = commit.get("author") if isinstance(commit.get("author"), dict) else {}
        user = author.get("user") if isinstance(author.get("user"), dict) else {}
        commits.append(
            {
                "message": commit.get("message") or "",
                "author": {
                    "name": author.get("name"),
                    "email": author.get("email"),
                    "login": user.get("login"),
                    "type": user.get("__typename"),
                },
            }
        )
    return commits


def _safe_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _parse_graphql_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _safe_graphql_errors(errors: Any) -> str:
    if not isinstance(errors, list):
        return "unknown GraphQL error"
    messages: list[str] = []
    for error in errors[:3]:
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            messages.append(error["message"])
    return "; ".join(messages) or "unknown GraphQL error"


def _graphql_has_not_found(errors: Any) -> bool:
    if not isinstance(errors, list):
        return False
    for error in errors:
        if not isinstance(error, dict):
            continue
        if str(error.get("type") or "").upper() == "NOT_FOUND":
            return True
        if "not found" in str(error.get("message") or "").lower():
            return True
    return False
