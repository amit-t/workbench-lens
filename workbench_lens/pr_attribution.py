"""AI PR attribution and delivery-signal output for WBL-PRD-002."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from statistics import mean
from typing import Any, Iterable, Protocol
from urllib.parse import urlparse

from .config import EffectiveConfig
from .github_client import GitHubError, GitHubNotFound

CLASSIFICATIONS = ("known_ai", "suspected_ai", "human", "unknown")
STATES = ("open", "closed", "merged")
BODY_EXCERPT_LIMIT = 500
COMMIT_EXCERPT_LIMIT = 200
KNOWN_AI_THRESHOLD = 90
SUSPECTED_AI_THRESHOLD = 50

_TOKEN_PATTERNS = [
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?i)\b(token|password|secret|api[_-]?key)\s*[:=]\s*[^\s]+"),
]


class PullRequestClientProtocol(Protocol):
    def list_pull_requests(self, owner: str, repo: str, since: datetime | None = None) -> list[dict[str, Any]]: ...


def classify_pull_request(pr: dict[str, Any], config: EffectiveConfig) -> dict[str, Any]:
    """Classify one PR with confidence and concrete evidence reasons."""

    reasons: list[dict[str, Any]] = []
    strong_score = 0
    medium_score = 0

    author = pr.get("author") if isinstance(pr.get("author"), dict) else {}
    author_login = _optional_str(author.get("login"))
    author_type = _optional_str(author.get("type"))
    ai_aliases = _normalized_terms(config.ai_aliases)
    non_people = _normalized_terms(config.non_people)

    author_alias = _matching_term(author_login, ai_aliases)
    if author_alias:
        strong_score += 95
        reasons.append(_reason("author_match", "author", author_login, 95, f"Author login matches configured AI alias `{author_alias}`."))

    body_pattern = _matching_pattern(_optional_str(pr.get("body")), config.marker_patterns.get("body", []))
    if body_pattern:
        strong_score += 90
        reasons.append(_reason("body_marker", "body", body_pattern, 90, "PR body contains configured AI marker."))

    commit_pattern = _matching_commit_pattern(pr.get("commits"), config.marker_patterns.get("commit_message", []), ai_aliases)
    if commit_pattern:
        strong_score += 90
        reasons.append(_reason("commit_marker", "commit_message", commit_pattern, 90, "Commit message contains configured AI marker."))

    branch_pattern = _matching_pattern(_optional_str(pr.get("head_branch")), config.marker_patterns.get("branch", []))
    if branch_pattern:
        medium_score += 65
        reasons.append(_reason("branch_marker", "head_branch", branch_pattern, 65, "Head branch matches configured AI pattern."))

    title_pattern = _matching_pattern(_optional_str(pr.get("title")), config.marker_patterns.get("title", []))
    if title_pattern:
        medium_score += 55
        reasons.append(_reason("title_marker", "title", title_pattern, 55, "PR title matches configured AI pattern."))

    if strong_score > 0:
        confidence = min(100, strong_score + min(5, medium_score // 25))
        return {"classification": "known_ai", "confidence": confidence, "reasons": reasons}

    if medium_score >= SUSPECTED_AI_THRESHOLD:
        confidence = min(KNOWN_AI_THRESHOLD - 1, medium_score)
        return {"classification": "suspected_ai", "confidence": confidence, "reasons": reasons}

    non_person = _matching_term(author_login, non_people) or _looks_like_bot(author_login, author_type)
    if non_person:
        reasons.append(_reason("non_person_automation", "author", author_login, 50, "Author is configured non-person automation without AI marker."))
        return {"classification": "unknown", "confidence": 50, "reasons": reasons}

    if author_login:
        reasons.append(_reason("human_author_no_marker", "author", author_login, 80, "Human-looking author has no configured AI marker."))
        return {"classification": "human", "confidence": 80, "reasons": reasons}

    reasons.append(_reason("missing_author", "author", None, 25, "PR has no author metadata and no configured AI marker."))
    return {"classification": "unknown", "confidence": 25, "reasons": reasons}


def scan_pr_attribution(
    config: EffectiveConfig,
    client: PullRequestClientProtocol,
    inventory: dict[str, Any],
    *,
    fetched_at: str | None = None,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    """Fetch, classify, and aggregate PRs from a WBL-PRD-001 inventory."""

    org = config.org or _optional_str(inventory.get("org"))
    if not org:
        raise ValueError("org is required")

    now_dt = _coerce_datetime(now) or datetime.now(UTC).replace(microsecond=0)
    fetched = fetched_at or _isoformat_z(now_dt)
    window_start = None if config.pr_all_time else now_dt - timedelta(days=config.pr_window_days)
    time_window = _time_window(config, window_start)

    scopes_by_repo = _repo_scopes(inventory, org)
    pull_requests: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    seen_prs: set[str] = set()

    for full_name, scopes in scopes_by_repo.items():
        owner, repo = full_name.split("/", 1)
        try:
            raw_prs = client.list_pull_requests(owner, repo, since=window_start)
        except GitHubNotFound:
            findings.extend(_inaccessible_findings(full_name, scopes))
            continue
        except GitHubError as exc:
            findings.append(
                _finding(
                    "error",
                    "repo_pr_scan_failed",
                    f"PR metadata could not be fetched for {full_name}; scan continued.",
                    full_name,
                    scopes,
                    {"error": str(exc)},
                )
            )
            continue

        for raw_pr in raw_prs:
            normalized = _normalize_pr(raw_pr, owner, repo, scopes, config)
            if not config.pr_all_time and not _in_window(normalized, window_start):
                continue
            pr_key = normalized["id"]
            if pr_key in seen_prs:
                continue
            seen_prs.add(pr_key)
            pull_requests.append(normalized)

    pull_requests.sort(key=lambda pr: (pr["repo"]["full_name"], pr["number"]))
    summary = _summary(pull_requests, scopes_by_repo)
    counts = _counts(pull_requests, org)

    return {
        "org": org,
        "fetched_at": fetched,
        "inventory_fetched_at": inventory.get("fetched_at"),
        "time_window": time_window,
        "config_effective": config.to_json(),
        "summary": summary,
        "counts": counts,
        "pull_requests": pull_requests,
        "findings": findings,
        "api_usage": _api_usage(client),
    }


def _normalize_pr(
    raw_pr: dict[str, Any], owner: str, repo: str, scopes: list[dict[str, Any]], config: EffectiveConfig
) -> dict[str, Any]:
    number = int(raw_pr.get("number") or 0)
    classification = classify_pull_request(raw_pr, config)
    state = _state(raw_pr)
    body_excerpt, body_truncated = _safe_excerpt(_optional_str(raw_pr.get("body")) or "", BODY_EXCERPT_LIMIT)
    commit_messages, commit_authors = _commit_outputs(raw_pr.get("commits"))
    workbench_repos = sorted({scope["workbench_repo"] for scope in scopes if scope.get("workbench_repo")})
    scope_types = sorted({scope["scope"] for scope in scopes})
    created_at = _optional_str(raw_pr.get("created_at"))
    merged_at = _optional_str(raw_pr.get("merged_at"))

    return {
        "id": f"{owner}/{repo}#{number}",
        "number": number,
        "title": _optional_str(raw_pr.get("title")) or "",
        "url": _optional_str(raw_pr.get("url")),
        "repo": {
            "owner": owner,
            "name": repo,
            "full_name": f"{owner}/{repo}",
            "scope": scope_types[0] if len(scope_types) == 1 else "mixed",
            "scope_types": scope_types,
            "workbench_repos": workbench_repos,
        },
        "base_branch": _optional_str(raw_pr.get("base_branch")),
        "head_branch": _optional_str(raw_pr.get("head_branch")),
        "author": _author(raw_pr),
        "state": state,
        "created_at": created_at,
        "updated_at": _optional_str(raw_pr.get("updated_at")),
        "merged_at": merged_at,
        "closed_at": _optional_str(raw_pr.get("closed_at")),
        "merge_commit_sha": _optional_str(raw_pr.get("merge_commit_sha")),
        "labels": _labels(raw_pr.get("labels")),
        "body_excerpt": body_excerpt,
        "body_excerpt_truncated": body_truncated,
        "review_count": _safe_int(raw_pr.get("review_count")),
        "requested_review_count": _safe_int(raw_pr.get("requested_review_count")),
        "commit_authors": commit_authors,
        "commit_message_excerpts": commit_messages,
        "classification": classification["classification"],
        "confidence": classification["confidence"],
        "reasons": classification["reasons"],
        "signals": {
            "merge_latency_hours": _latency_hours(created_at, merged_at),
            "has_reviews": _safe_int(raw_pr.get("review_count")) > 0,
        },
    }


def _repo_scopes(inventory: dict[str, Any], org: str) -> dict[str, list[dict[str, Any]]]:
    scopes: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for workbench in inventory.get("workbenches", []):
        if not isinstance(workbench, dict) or workbench.get("classification") != "verified_workbench":
            continue
        full_name = _repo_full_name(workbench, org)
        if not full_name:
            continue
        repo_name = full_name.split("/", 1)[1]
        scopes[full_name].append(
            {
                "scope": "workbench",
                "workbench_repo": _optional_str(workbench.get("repo")) or repo_name,
                "workbench_full_name": full_name,
                "workbench_label": workbench.get("label"),
            }
        )

    for registered_repo in inventory.get("registered_repos", []):
        if not isinstance(registered_repo, dict):
            continue
        full_name = _repo_full_name(registered_repo, org)
        if not full_name:
            continue
        scopes[full_name].append(
            {
                "scope": "registered_code",
                "workbench_repo": _optional_str(registered_repo.get("workbench_repo")),
                "workbench_full_name": _optional_str(registered_repo.get("workbench_full_name")),
                "workbench_label": _optional_str(registered_repo.get("workbench_label")),
                "registered_repo_role": _optional_str(registered_repo.get("role")),
            }
        )

    return dict(scopes)


def _repo_full_name(row: dict[str, Any], org: str) -> str | None:
    full_name = _optional_str(row.get("full_name"))
    if full_name and "/" in full_name:
        return _clean_full_name(full_name)
    url = _optional_str(row.get("url"))
    if url:
        parsed = _full_name_from_url(url)
        if parsed:
            return parsed
    name = _optional_str(row.get("name") or row.get("repo"))
    if not name:
        return None
    if "/" in name:
        return _clean_full_name(name)
    return f"{org}/{name}"


def _full_name_from_url(url: str) -> str | None:
    if ":" in url and "://" not in url and "@" in url:
        path = url.split(":", 1)[1]
        if path.endswith(".git"):
            path = path[:-4]
        parts = [part for part in path.split("/") if part]
        if len(parts) >= 2:
            return _clean_full_name(f"{parts[-2]}/{parts[-1]}")
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    parts = [part for part in path.split("/") if part]
    if len(parts) >= 2:
        return _clean_full_name(f"{parts[-2]}/{parts[-1]}")
    return None


def _clean_full_name(value: str) -> str:
    owner, repo = value.strip().strip("/").split("/", 1)
    if repo.endswith(".git"):
        repo = repo[:-4]
    return f"{owner}/{repo}"


def _in_window(pr: dict[str, Any], window_start: datetime | None) -> bool:
    if window_start is None:
        return True
    for key in ("created_at", "updated_at", "merged_at"):
        value = _parse_datetime(pr.get(key))
        if value and value >= window_start:
            return True
    return False


def _time_window(config: EffectiveConfig, window_start: datetime | None) -> dict[str, Any]:
    if config.pr_all_time:
        return {"mode": "all", "rule": "all fetched PRs are included"}
    return {
        "mode": "rolling",
        "days": config.pr_window_days,
        "started_at": _isoformat_z(window_start) if window_start else None,
        "rule": "PRs are included when created_at, updated_at, or merged_at falls inside the window",
    }


def _summary(pull_requests: list[dict[str, Any]], scopes_by_repo: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    by_classification = _classification_counts(pull_requests)
    by_state = {state: 0 for state in STATES}
    for pr in pull_requests:
        by_state[pr["state"]] = by_state.get(pr["state"], 0) + 1
    total = len(pull_requests)
    known = by_classification["known_ai"]
    suspected = by_classification["suspected_ai"]
    latencies = [pr["signals"]["merge_latency_hours"] for pr in pull_requests if pr["signals"]["merge_latency_hours"] is not None]
    return {
        "repo_count": len(scopes_by_repo),
        "pr_count": total,
        "counts_by_classification": by_classification,
        "counts_by_state": by_state,
        "merged_pr_count": by_state.get("merged", 0),
        "open_pr_count": by_state.get("open", 0),
        "known_ai_pr_ratio": _ratio(known, total),
        "known_plus_suspected_ai_pr_ratio": _ratio(known + suspected, total),
        "merge_latency_hours": _latency_distribution(latencies),
    }


def _counts(pull_requests: list[dict[str, Any]], org: str) -> dict[str, Any]:
    by_org = {org: _empty_count_bucket()}
    by_repo: dict[str, dict[str, int]] = {}
    by_workbench: dict[str, dict[str, int]] = {}
    by_classification = _classification_counts(pull_requests)
    by_state = {state: 0 for state in STATES}

    for pr in pull_requests:
        _increment_bucket(by_org[org], pr)
        repo_full_name = pr["repo"]["full_name"]
        by_repo.setdefault(repo_full_name, _empty_count_bucket())
        _increment_bucket(by_repo[repo_full_name], pr)
        for workbench_repo in pr["repo"].get("workbench_repos", []):
            by_workbench.setdefault(workbench_repo, _empty_count_bucket())
            _increment_bucket(by_workbench[workbench_repo], pr)
        by_state[pr["state"]] = by_state.get(pr["state"], 0) + 1

    return {
        "by_org": by_org,
        "by_workbench": by_workbench,
        "by_repo": by_repo,
        "by_classification": by_classification,
        "by_state": by_state,
    }


def _classification_counts(pull_requests: list[dict[str, Any]]) -> dict[str, int]:
    counts = {classification: 0 for classification in CLASSIFICATIONS}
    for pr in pull_requests:
        counts[pr["classification"]] = counts.get(pr["classification"], 0) + 1
    return counts


def _empty_count_bucket() -> dict[str, int]:
    bucket = {"total": 0}
    bucket.update({classification: 0 for classification in CLASSIFICATIONS})
    bucket.update({state: 0 for state in STATES})
    return bucket


def _increment_bucket(bucket: dict[str, int], pr: dict[str, Any]) -> None:
    bucket["total"] += 1
    bucket[pr["classification"]] = bucket.get(pr["classification"], 0) + 1
    bucket[pr["state"]] = bucket.get(pr["state"], 0) + 1


def _latency_distribution(latencies: list[float]) -> dict[str, Any]:
    if not latencies:
        return {"count": 0, "min": None, "p50": None, "p90": None, "max": None, "avg": None}
    ordered = sorted(latencies)
    return {
        "count": len(ordered),
        "min": round(ordered[0], 2),
        "p50": round(_percentile(ordered, 50), 2),
        "p90": round(_percentile(ordered, 90), 2),
        "max": round(ordered[-1], 2),
        "avg": round(mean(ordered), 2),
    }


def _percentile(values: list[float], percentile: int) -> float:
    if len(values) == 1:
        return values[0]
    index = (len(values) - 1) * (percentile / 100)
    lower = int(index)
    upper = min(lower + 1, len(values) - 1)
    fraction = index - lower
    return values[lower] + (values[upper] - values[lower]) * fraction


def _ratio(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return round(numerator / denominator, 4)


def _latency_hours(created_at: str | None, merged_at: str | None) -> float | None:
    created = _parse_datetime(created_at)
    merged = _parse_datetime(merged_at)
    if not created or not merged or merged < created:
        return None
    return round((merged - created).total_seconds() / 3600, 2)


def _state(pr: dict[str, Any]) -> str:
    raw_state = (_optional_str(pr.get("state")) or "").lower()
    if raw_state == "merged" or pr.get("merged_at"):
        return "merged"
    if raw_state == "open":
        return "open"
    return "closed"


def _author(pr: dict[str, Any]) -> dict[str, Any]:
    author = pr.get("author") if isinstance(pr.get("author"), dict) else {}
    return {"login": _optional_str(author.get("login")), "type": _optional_str(author.get("type"))}


def _labels(labels: Any) -> list[str]:
    if not isinstance(labels, list):
        return []
    return [str(label) for label in labels if label]


def _commit_outputs(commits: Any) -> tuple[list[str], list[dict[str, Any]]]:
    if not isinstance(commits, list):
        return [], []
    messages: list[str] = []
    authors: list[dict[str, Any]] = []
    seen_authors: set[tuple[str | None, str | None, str | None]] = set()
    for commit in commits:
        if not isinstance(commit, dict):
            continue
        message = _optional_str(commit.get("message")) or ""
        if message:
            excerpt, _truncated = _safe_excerpt(message, COMMIT_EXCERPT_LIMIT)
            messages.append(excerpt)
        author = commit.get("author") if isinstance(commit.get("author"), dict) else {}
        normalized_author = {
            "login": _optional_str(author.get("login")),
            "name": _optional_str(author.get("name")),
            "type": _optional_str(author.get("type")),
        }
        key = (normalized_author["login"], normalized_author["name"], normalized_author["type"])
        if any(key) and key not in seen_authors:
            seen_authors.add(key)
            authors.append(normalized_author)
    return messages, authors


def _safe_excerpt(text: str, limit: int) -> tuple[str, bool]:
    redacted = _redact_secrets(text)
    truncated = len(redacted) > limit
    if truncated:
        return redacted[:limit], True
    return redacted, False


def _redact_secrets(text: str) -> str:
    redacted = text
    for pattern in _TOKEN_PATTERNS:
        redacted = pattern.sub(lambda match: f"{match.group(1)}=[REDACTED]" if match.lastindex else "[REDACTED]", redacted)
    return redacted


def _matching_commit_pattern(commits: Any, patterns: Iterable[str], ai_aliases: set[str]) -> str | None:
    if not isinstance(commits, list):
        return None
    for commit in commits:
        if not isinstance(commit, dict):
            continue
        message = _optional_str(commit.get("message")) or ""
        pattern = _matching_pattern(message, patterns)
        if pattern:
            return pattern
        alias = _matching_term(message, ai_aliases)
        if alias:
            return alias
    return None


def _matching_pattern(value: str | None, patterns: Iterable[str]) -> str | None:
    if not value:
        return None
    for pattern in patterns:
        try:
            if re.search(pattern, value, flags=re.IGNORECASE | re.MULTILINE):
                return pattern
        except re.error:
            continue
    return None


def _matching_term(value: str | None, terms: set[str]) -> str | None:
    if not value:
        return None
    normalized_value = value.lower()
    for term in sorted(terms, key=len, reverse=True):
        if term and term in normalized_value:
            return term
    return None


def _normalized_terms(values: Iterable[str]) -> set[str]:
    return {value.strip().lower() for value in values if value and value.strip()}


def _looks_like_bot(author_login: str | None, author_type: str | None) -> bool:
    login = (author_login or "").lower()
    kind = (author_type or "").lower()
    return kind == "bot" or login.endswith("[bot]")


def _reason(code: str, field: str, evidence: Any, score: int, message: str) -> dict[str, Any]:
    return {"code": code, "field": field, "evidence": evidence, "score": score, "message": message}


def _inaccessible_findings(full_name: str, scopes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    registered_scopes = [scope for scope in scopes if scope.get("scope") == "registered_code"]
    if registered_scopes:
        for scope in registered_scopes:
            findings.append(
                _finding(
                    "warning",
                    "registered_repo_inaccessible",
                    f"Registered code repo {full_name} was inaccessible; scan continued.",
                    full_name,
                    [scope],
                    {"repo": full_name},
                )
            )
        return findings
    return [
        _finding(
            "warning",
            "workbench_repo_inaccessible",
            f"Workbench repo {full_name} was inaccessible during PR scan; scan continued.",
            full_name,
            scopes,
            {"repo": full_name},
        )
    ]


def _finding(
    severity: str,
    kind: str,
    message: str,
    repo: str,
    scopes: list[dict[str, Any]],
    evidence: dict[str, Any],
) -> dict[str, Any]:
    workbench_repos = sorted({scope.get("workbench_repo") for scope in scopes if scope.get("workbench_repo")})
    return {
        "severity": severity,
        "type": kind,
        "repo": repo,
        "workbench_repo": workbench_repos[0] if len(workbench_repos) == 1 else None,
        "workbench_repos": workbench_repos,
        "message": message,
        "evidence": evidence,
    }


def _api_usage(client: PullRequestClientProtocol) -> dict[str, int]:
    usage = getattr(client, "usage", None)
    if usage is not None and hasattr(usage, "to_json"):
        return usage.to_json()
    fetches = getattr(client, "fetches", [])
    return {"pr_list_requests": len(fetches)}


def _coerce_datetime(value: str | datetime | None) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    return _parse_datetime(value)


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _isoformat_z(value: datetime | None) -> str | None:
    if value is None:
        return None
    normalized = value.astimezone(UTC).replace(microsecond=0)
    return normalized.isoformat().replace("+00:00", "Z")


def _safe_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return str(value)
