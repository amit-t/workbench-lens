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
from typing import Any, Protocol

GITHUB_API = "https://api.github.com"


class GitHubClientProtocol(Protocol):
    def list_org_repos(self, org: str) -> list[dict[str, Any]]: ...

    def get_repo_text(self, org: str, repo: str, path: str, ref: str | None = None) -> str | None: ...


@dataclass(slots=True)
class ApiUsage:
    repo_list_requests: int = 0
    contents_requests: int = 0
    contents_missing: int = 0
    contents_errors: int = 0

    def to_json(self) -> dict[str, int]:
        return {
            "repo_list_requests": self.repo_list_requests,
            "contents_requests": self.contents_requests,
            "contents_missing": self.contents_missing,
            "contents_errors": self.contents_errors,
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
