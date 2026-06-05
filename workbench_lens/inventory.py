"""Workbench discovery, identity verification, and inventory output."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from .config import EffectiveConfig
from .github_client import GitHubClientProtocol
from .project_conf import ParsedProjectConf, ProjectConfParseError, parse_project_conf

WORKBENCH_TOPIC = "ai-workbench"
WORKBENCH_CONTENT_PATHS = [
    ".workbench-manifest.json",
    "project.conf",
    ".workbench-state/template-version.json",
    ".workbench-state/approved.json",
    ".workbench-state/published.json",
]


def scan_inventory(config: EffectiveConfig, client: GitHubClientProtocol, fetched_at: str | None = None) -> dict[str, Any]:
    if not config.org:
        raise ValueError("org is required")
    fetched = fetched_at or datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    repos = client.list_org_repos(config.org)
    candidates = [repo for repo in repos if _is_candidate(repo, config.repo_prefixes)]

    workbenches: list[dict[str, Any]] = []
    registered_repos: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []

    for repo in candidates:
        workbench, parsed_conf, repo_findings = _inspect_candidate(config, client, repo)
        workbenches.append(workbench)
        findings.extend(repo_findings)
        if parsed_conf:
            registered_repos.extend(_registered_repos(workbench, parsed_conf))

    summary = _summary(workbenches, registered_repos)

    return {
        "org": config.org,
        "fetched_at": fetched,
        "config_effective": config.to_json(),
        "summary": summary,
        "workbenches": workbenches,
        "registered_repos": registered_repos,
        "findings": findings,
        "api_usage": _api_usage(client),
    }


def _inspect_candidate(
    config: EffectiveConfig, client: GitHubClientProtocol, repo: dict[str, Any]
) -> tuple[dict[str, Any], ParsedProjectConf | None, list[dict[str, Any]]]:
    org = config.org or ""
    repo_name = str(repo.get("name") or "")
    default_branch = _optional_str(repo.get("default_branch"))
    topics = _topics(repo)
    prefix_matches = [prefix for prefix in config.repo_prefixes if repo_name.startswith(prefix)]
    topic_match = WORKBENCH_TOPIC in topics

    contents: dict[str, str | None] = {}
    for path in WORKBENCH_CONTENT_PATHS:
        contents[path] = client.get_repo_text(org, repo_name, path, ref=default_branch)

    manifest_text = contents[".workbench-manifest.json"]
    project_conf_text = contents["project.conf"]
    template_text = contents[".workbench-state/template-version.json"]
    approved_text = contents[".workbench-state/approved.json"]
    published_text = contents[".workbench-state/published.json"]

    findings: list[dict[str, Any]] = []
    manifest: dict[str, Any] | None = None
    manifest_valid = False
    if manifest_text is not None:
        try:
            parsed_manifest = json.loads(manifest_text or "{}")
            if isinstance(parsed_manifest, dict):
                manifest = parsed_manifest
                manifest_valid = True
            else:
                findings.append(_finding("error", repo_name, "manifest_parse_failed", "Workbench manifest is not a JSON object.", {"path": ".workbench-manifest.json"}))
        except json.JSONDecodeError as exc:
            findings.append(_finding("error", repo_name, "manifest_parse_failed", "Workbench manifest is not valid JSON.", {"path": ".workbench-manifest.json", "error": exc.msg}))

    parsed_conf: ParsedProjectConf | None = None
    project_conf_present = project_conf_text is not None
    if project_conf_text is not None:
        try:
            parsed_conf = parse_project_conf(project_conf_text)
        except ProjectConfParseError as exc:
            findings.append(_finding("error", repo_name, "project_conf_parse_failed", "project.conf could not be parsed safely; repository scan continued.", {"path": "project.conf", "error": str(exc)}))
    else:
        findings.append(_finding("warning", repo_name, "missing_project_conf", "Candidate is missing project.conf identity/config file.", {"path": "project.conf"}))

    classification = _classification(project_conf_present, manifest_valid, manifest_text is not None)

    if not topic_match:
        findings.append(_finding("warning", repo_name, "missing_topic", "Candidate does not carry ai-workbench topic.", {"expected_topic": WORKBENCH_TOPIC, "topics": topics}))
    if topic_match and not prefix_matches:
        findings.append(_finding("info", repo_name, "prefix_mismatch", "Topic-matched candidate does not match configured workbench prefixes.", {"repo": repo_name, "configured_prefixes": config.repo_prefixes}))
    if manifest_text is None:
        findings.append(_finding("warning", repo_name, "missing_manifest", "Candidate is missing .workbench-manifest.json identity proof.", {"path": ".workbench-manifest.json"}))
    if template_text is None and classification != "rejected_candidate":
        findings.append(_finding("warning", repo_name, "missing_template_version", "Candidate is missing .workbench-state/template-version.json.", {"path": ".workbench-state/template-version.json"}))
    if bool(repo.get("archived")):
        findings.append(_finding("info", repo_name, "archived_repo", "Workbench repository is archived and excluded from active counts by default.", {"archived": True}))

    template_version = _template_version(template_text)
    approved = _json_status(approved_text)
    published = _json_status(published_text)

    label = parsed_conf.label if parsed_conf else _optional_str((manifest or {}).get("label") if manifest else None)
    workbench_repo_url = parsed_conf.workbench_repo_url if parsed_conf else None
    template_upstream_url = parsed_conf.template_upstream_url if parsed_conf else None
    graphify_mode = parsed_conf.graphify_mode if parsed_conf else None
    precision_mode = parsed_conf.precision_mode if parsed_conf else None

    workbench = {
        "repo": repo_name,
        "full_name": _optional_str(repo.get("full_name")) or f"{org}/{repo_name}",
        "url": _optional_str(repo.get("html_url")) or workbench_repo_url,
        "owner": _owner(repo),
        "visibility": _optional_str(repo.get("visibility")),
        "default_branch": default_branch,
        "created_at": _optional_str(repo.get("created_at")),
        "pushed_at": _optional_str(repo.get("pushed_at")),
        "archived": bool(repo.get("archived")),
        "topics": topics,
        "prefix_matches": prefix_matches,
        "topic_match": topic_match,
        "classification": classification,
        "identity_files": {
            ".workbench-manifest.json": manifest_text is not None,
            "project.conf": project_conf_present,
            ".workbench-state/template-version.json": template_text is not None,
            ".workbench-state/approved.json": approved_text is not None,
            ".workbench-state/published.json": published_text is not None,
        },
        "label": label,
        "workbench_repo_url": workbench_repo_url,
        "template_upstream_url": template_upstream_url,
        "template_version": template_version,
        "graphify_mode": graphify_mode,
        "precision_mode": precision_mode,
        "approved": approved,
        "published": published,
        "registered_repo_count": len(parsed_conf.repos) if parsed_conf else 0,
    }
    return workbench, parsed_conf, findings


def _classification(project_conf_present: bool, manifest_valid: bool, manifest_present: bool) -> str:
    if project_conf_present and manifest_valid:
        return "verified_workbench"
    if project_conf_present or manifest_valid:
        return "probable_workbench"
    if manifest_present and not manifest_valid:
        return "rejected_candidate"
    return "candidate_only"


def _is_candidate(repo: dict[str, Any], prefixes: list[str]) -> bool:
    name = str(repo.get("name") or "")
    return any(name.startswith(prefix) for prefix in prefixes) or WORKBENCH_TOPIC in _topics(repo)


def _topics(repo: dict[str, Any]) -> list[str]:
    topics = repo.get("topics")
    if isinstance(topics, list):
        return sorted(str(topic) for topic in topics if topic)
    repository_topics = repo.get("repositoryTopics") or repo.get("repository_topics")
    if isinstance(repository_topics, dict):
        nodes = repository_topics.get("nodes")
        if isinstance(nodes, list):
            names = []
            for node in nodes:
                if isinstance(node, dict):
                    topic = node.get("topic")
                    if isinstance(topic, dict) and topic.get("name"):
                        names.append(str(topic["name"]))
            return sorted(names)
    return []


def _owner(repo: dict[str, Any]) -> dict[str, Any] | None:
    owner = repo.get("owner")
    if not isinstance(owner, dict):
        return None
    return {"login": _optional_str(owner.get("login")), "type": _optional_str(owner.get("type"))}


def _template_version(template_text: str | None) -> str | None:
    if template_text is None:
        return None
    try:
        data = json.loads(template_text or "{}")
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    for key in ("template_version", "version", "templateVersion"):
        value = data.get(key)
        if value is not None:
            return str(value)
    return None


def _json_status(text: str | None) -> dict[str, Any] | None:
    if text is None:
        return None
    try:
        data = json.loads(text or "{}")
    except json.JSONDecodeError:
        return {"present": True, "parse_error": True}
    if isinstance(data, dict):
        result = dict(data)
        result.setdefault("present", True)
        return result
    return {"present": True, "value": data}


def _registered_repos(workbench: dict[str, Any], parsed_conf: ParsedProjectConf) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for repo in parsed_conf.repos:
        row = repo.to_json()
        row.update(
            {
                "workbench_repo": workbench["repo"],
                "workbench_full_name": workbench["full_name"],
                "workbench_label": workbench.get("label"),
            }
        )
        rows.append(row)
    return rows


def _summary(workbenches: list[dict[str, Any]], registered_repos: list[dict[str, Any]]) -> dict[str, int]:
    classified_workbenches = [wb for wb in workbenches if wb.get("classification") in {"verified_workbench", "probable_workbench"}]
    active = [wb for wb in classified_workbenches if not wb.get("archived")]
    archived = [wb for wb in classified_workbenches if wb.get("archived")]
    return {
        "candidate_count": len(workbenches),
        "workbench_count": len(classified_workbenches),
        "active_workbench_count": len(active),
        "archived_workbench_count": len(archived),
        "registered_repo_count": len(registered_repos),
    }


def _api_usage(client: GitHubClientProtocol) -> dict[str, int]:
    usage = getattr(client, "usage", None)
    if usage is not None and hasattr(usage, "to_json"):
        return usage.to_json()
    list_calls = getattr(client, "list_calls", [])
    content_requests = getattr(client, "content_requests", [])
    return {
        "repo_list_requests": len(list_calls),
        "contents_requests": len(content_requests),
        "contents_missing": 0,
        "contents_errors": 0,
    }


def _finding(severity: str, repo: str, kind: str, message: str, evidence: dict[str, Any]) -> dict[str, Any]:
    return {
        "severity": severity,
        "workbench_repo": repo,
        "type": kind,
        "message": message,
        "evidence": evidence,
    }


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return str(value)
