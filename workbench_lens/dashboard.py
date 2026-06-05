"""Static local dashboard bundle for WBL-PRD-004.

Dashboard generation is deliberately pure: it consumes already-generated JSON
from inventory, PR attribution, and analytics reducers, then writes a static
HTML/asset bundle. It does not call GitHub, does not need credentials, and does
not copy raw artifact bodies, raw snapshots, PR body excerpts, or contributor
leaderboard data into the bundle.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

from .config import EffectiveConfig

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("github_pat", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}")),
    ("authorization_header", re.compile(r"(?i)Authorization\s*:\s*(?:Bearer|token)\s+[A-Za-z0-9._\-]{12,}")),
)

FINDING_TYPES_IN_ACTION_REQUIRED = {
    "scan_stale",
    "missing_template_version",
    "project_conf_parse_failed",
    "ledger_drift",
    "ledger_status_disagrees",
    "approved_ledger_missing_file",
    "published_ledger_missing_file",
    "rejected_ledger_missing_file",
    "file_status_not_in_ledger",
    "pr_attribution_ambiguous",
    "registered_repo_inaccessible",
    "missing_project_conf",
    "missing_manifest",
    "target_repo_unknown",
    "stale_draft",
    "stale_published_waiting_approval",
}

PR_DATE_FIELDS = ("created_at", "updated_at", "merged_at", "closed_at")
ARTIFACT_DATE_FIELDS = ("created_at",)
FUNNEL_ORDER = (
    ("draft", "Draft"),
    ("published", "Published"),
    ("approved", "Approved"),
    ("rejected", "Rejected"),
    ("execution_started", "Execution evidence started"),
    ("code_merged", "Code merged evidence"),
)
STATUS_LABELS = {
    "clean": "Clean",
    "warnings": "Warning",
    "warning": "Warning",
    "error": "Error",
    "unknown": "Unknown",
    "current": "Current",
    "behind": "Behind",
}


def build_dashboard_bundle(
    config: EffectiveConfig,
    inventory: dict[str, Any],
    pr_output: dict[str, Any],
    analytics: dict[str, Any],
    *,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    """Write static dashboard bundle and return generated dashboard data."""

    output_dir = config.dashboard_output_path
    assets_dir = output_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    data = create_dashboard_data(config, inventory, pr_output, analytics, now=now)
    data = _redact_data(data)
    json_text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    (assets_dir / "dashboard-data.json").write_text(json_text, encoding="utf-8")
    (assets_dir / "dashboard.js").write_text(_dashboard_js(), encoding="utf-8")
    (assets_dir / "styles.css").write_text(_dashboard_css(), encoding="utf-8")
    (output_dir / "index.html").write_text(_dashboard_html(data), encoding="utf-8")
    return data


def create_dashboard_data(
    config: EffectiveConfig,
    inventory: dict[str, Any],
    pr_output: dict[str, Any],
    analytics: dict[str, Any],
    *,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    """Create precomputed dashboard JSON for default 90-day and all-time views."""

    reference_now = _coerce_datetime(now) or _latest_datetime(inventory, pr_output, analytics) or datetime.now(UTC).replace(microsecond=0)
    last_fetched_at = _last_fetched_at(inventory, pr_output, analytics)
    global_findings = _combined_findings(inventory, pr_output, analytics)
    global_warnings = _global_warnings(config, last_fetched_at, reference_now)
    template_rows = [row for row in analytics.get("template_health", []) if isinstance(row, dict)]
    windows = {
        "last_90_days": _window_payload(
            config,
            inventory,
            pr_output,
            analytics,
            template_rows,
            global_findings,
            global_warnings,
            reference_now,
            days=config.default_window_days,
        ),
        "all_time": _window_payload(
            config,
            inventory,
            pr_output,
            analytics,
            template_rows,
            global_findings,
            global_warnings,
            reference_now,
            days=None,
        ),
    }
    org = _optional_str(inventory.get("org") or pr_output.get("org") or analytics.get("org") or config.org)
    payload = {
        "schema_version": "WBL-PRD-004.v1",
        "org": org,
        "generated_at": _isoformat_z(reference_now),
        "last_fetched_at": last_fetched_at,
        "default_window": "last_90_days",
        "default_window_days": config.default_window_days,
        "source_timestamps": {
            "inventory_fetched_at": _optional_str(inventory.get("fetched_at")),
            "prs_fetched_at": _optional_str(pr_output.get("fetched_at")),
            "analytics_generated_at": _optional_str(analytics.get("generated_at")),
        },
        "global_warnings": global_warnings,
        "route_order": [
            "action-required",
            "overview",
            "lifecycle-funnel",
            "workbenches",
            "ai-prs",
            "artifacts-epics",
            "template-health",
            "data-quality",
            "adoption-highlights",
        ],
        "windows": windows,
    }
    return _redact_data(payload)


def scan_paths_for_secrets(paths: Iterable[str | Path]) -> dict[str, Any]:
    """Scan files/directories for high-confidence token values."""

    findings: list[dict[str, Any]] = []
    for root in paths:
        path = Path(root)
        candidates = [path]
        if path.is_dir():
            candidates = [candidate for candidate in path.rglob("*") if candidate.is_file()]
        for candidate in candidates:
            try:
                text = candidate.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for line_number, line in enumerate(text.splitlines(), start=1):
                for name, pattern in SECRET_PATTERNS:
                    if pattern.search(line):
                        findings.append({"path": str(candidate), "line": line_number, "pattern": name})
    return {"finding_count": len(findings), "findings": findings}


def serve_dashboard(output_dir: Path, host: str, port: int) -> ThreadingHTTPServer:
    """Create a local static preview server for the dashboard bundle."""

    directory = str(output_dir.resolve())

    class DashboardHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=directory, **kwargs)

    return ThreadingHTTPServer((host, port), DashboardHandler)


def _window_payload(
    config: EffectiveConfig,
    inventory: dict[str, Any],
    pr_output: dict[str, Any],
    analytics: dict[str, Any],
    template_rows: list[dict[str, Any]],
    global_findings: list[dict[str, Any]],
    global_warnings: list[dict[str, Any]],
    reference_now: datetime,
    *,
    days: int | None,
) -> dict[str, Any]:
    prs = [_pr for _pr in _dict_rows(pr_output.get("pull_requests")) if _in_window(_pr, PR_DATE_FIELDS, reference_now, days)]
    artifacts = [artifact for artifact in _dict_rows(analytics.get("artifact_metrics")) if _in_window(artifact, ARTIFACT_DATE_FIELDS, reference_now, days)]
    artifact_paths = {_optional_str(artifact.get("path")) for artifact in artifacts if _optional_str(artifact.get("path"))}
    epic_rows = [row for row in _dict_rows(analytics.get("epic_evidence")) if _epic_in_window(row, artifact_paths, prs, days)]
    prd_coverage = [row for row in _dict_rows(analytics.get("prd_coverage")) if _optional_str(row.get("prd_path")) in artifact_paths or days is None]
    action_required = _action_required(global_findings, global_warnings, artifact_paths, days)
    workbench_rows = _workbench_rows(inventory, analytics, template_rows, artifacts, prs, global_findings, global_warnings)
    ai_prs = _ai_prs_payload(prs)
    funnel = _lifecycle_funnel(artifacts, epic_rows)
    data_quality = _data_quality_payload(global_findings, global_warnings, workbench_rows)
    payload = {
        "label": "All time" if days is None else f"Last {days} days",
        "days": days,
        "overview": _overview_payload(inventory, artifacts, prd_coverage, epic_rows, template_rows, ai_prs, action_required, global_warnings),
        "lifecycle_funnel": funnel,
        "workbenches": {"rows": workbench_rows, "filters": _filter_options(workbench_rows, artifacts, prs)},
        "ai_prs": ai_prs,
        "artifacts_epics": _artifacts_epics_payload(artifacts, prd_coverage, epic_rows),
        "template_health": {"rows": [_template_row(row) for row in template_rows], "summary": _template_summary(template_rows)},
        "data_quality": data_quality,
        "adoption_highlights": _adoption_highlights(artifacts, prs, template_rows, workbench_rows),
        "action_required": {"count": len(action_required), "items": action_required},
    }
    return _redact_data(payload)


def _overview_payload(
    inventory: dict[str, Any],
    artifacts: list[dict[str, Any]],
    prd_coverage: list[dict[str, Any]],
    epic_rows: list[dict[str, Any]],
    template_rows: list[dict[str, Any]],
    ai_prs: dict[str, Any],
    action_required: list[dict[str, Any]],
    global_warnings: list[dict[str, Any]],
) -> dict[str, Any]:
    workbenches = _dict_rows(inventory.get("workbenches"))
    classified = [wb for wb in workbenches if wb.get("classification") in {"verified_workbench", "probable_workbench"}]
    active = [wb for wb in classified if not wb.get("archived")]
    prds = [artifact for artifact in artifacts if artifact.get("artifact_type") == "prd"]
    tier_counts = Counter(_optional_str(row.get("tier")) or "unknown" for row in epic_rows)
    warnings = [warning["type"] for warning in global_warnings]
    scorecards = [
        _scorecard("verified_workbenches", "Verified workbenches", sum(1 for wb in workbenches if wb.get("classification") == "verified_workbench"), "#workbenches", warnings),
        _scorecard("active_workbenches", "Active workbenches", len(active), "#workbenches", warnings),
        _scorecard("ai_prs_known", "AI PRs, known only", ai_prs["known_count"], "#ai-prs", warnings),
        _scorecard("ai_prs_known_plus_suspected", "AI PRs, known + suspected", ai_prs["known_count"] + ai_prs["suspected_count"], "#ai-prs", warnings),
        _scorecard("artifacts_created", "Artifacts created", len(artifacts), "#artifacts-epics", warnings),
        _scorecard("approved_prds", "Approved PRDs", sum(1 for prd in prds if prd.get("status") == "approved"), "#lifecycle-funnel", warnings),
        _scorecard("epic_evidence_tiers", "Epic evidence tiers", len(epic_rows), "#artifacts-epics", warnings, detail=dict(sorted(tier_counts.items()))),
        _scorecard("workbenches_behind_template_latest", "Workbenches behind template latest", sum(1 for row in template_rows if row.get("drift_status") == "behind"), "#template-health", warnings),
        _scorecard("action_required_findings", "Action-required findings", len(action_required), "#action-required", warnings),
        _scorecard("last_fetched_timestamp", "Last fetched", 0, "#data-quality", warnings, display="See header timestamp"),
    ]
    return {"scorecards": scorecards, "prd_coverage_count": len(prd_coverage)}


def _scorecard(key: str, label: str, value: int, target: str, warnings: list[str], *, detail: dict[str, Any] | None = None, display: str | None = None) -> dict[str, Any]:
    return {"key": key, "label": label, "value": value, "display": display or str(value), "target": target, "warnings": list(warnings), "detail": detail or {}}


def _lifecycle_funnel(artifacts: list[dict[str, Any]], epic_rows: list[dict[str, Any]]) -> dict[str, Any]:
    prds = [artifact for artifact in artifacts if artifact.get("artifact_type") == "prd"]
    status_counts = Counter(_optional_str(prd.get("status")) or "unknown" for prd in prds)
    execution_started = sum(1 for row in epic_rows if _optional_str(row.get("tier")) in {"tier_2_execution_started", "tier_3_code_merged"})
    code_merged = sum(1 for row in epic_rows if _optional_str(row.get("tier")) == "tier_3_code_merged")
    counts = {
        "draft": status_counts.get("draft", 0),
        "published": status_counts.get("published", 0),
        "approved": status_counts.get("approved", 0),
        "rejected": status_counts.get("rejected", 0),
        "execution_started": execution_started,
        "code_merged": code_merged,
    }
    stages: list[dict[str, Any]] = []
    previous_count: int | None = None
    for key, label in FUNNEL_ORDER:
        count = counts[key]
        conversion = None if previous_count in (None, 0) else round(count / previous_count, 4)
        stages.append({"key": key, "label": label, "count": count, "conversion_from_previous": conversion})
        previous_count = count
    return {"stages": stages, "total_prds": len(prds)}


def _workbench_rows(
    inventory: dict[str, Any],
    analytics: dict[str, Any],
    template_rows: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
    prs: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    global_warnings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    artifacts_by_wb: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for artifact in artifacts:
        repo = _optional_str(artifact.get("workbench_repo"))
        if repo:
            artifacts_by_wb[repo].append(artifact)
    prs_by_wb: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for pr in prs:
        for repo in _pr_workbench_repos(pr):
            prs_by_wb[repo].append(pr)
    metrics_by_wb = {_optional_str(row.get("workbench_repo")): row for row in _dict_rows(analytics.get("workbench_metrics"))}
    template_by_wb = {_optional_str(row.get("workbench_repo")): row for row in template_rows}
    rows: list[dict[str, Any]] = []
    for wb in _dict_rows(inventory.get("workbenches")):
        repo = _optional_str(wb.get("repo"))
        if not repo:
            continue
        wb_artifacts = artifacts_by_wb.get(repo, [])
        wb_prs = prs_by_wb.get(repo, [])
        wb_findings = [finding for finding in findings if _optional_str(finding.get("workbench_repo")) == repo]
        template = _template_row(template_by_wb.get(repo, {}))
        data_quality = _row_quality(wb_findings, global_warnings)
        counts_by_type = Counter(_optional_str(artifact.get("artifact_type")) or "unknown" for artifact in wb_artifacts)
        prd_status_counts = Counter(_optional_str(artifact.get("status")) or "unknown" for artifact in wb_artifacts if artifact.get("artifact_type") == "prd")
        ai_counts = Counter(_optional_str(pr.get("classification")) or "unknown" for pr in wb_prs)
        metric = metrics_by_wb.get(repo) or {}
        rows.append(
            _redact_data(
                {
                    "repo": repo,
                    "full_name": _optional_str(wb.get("full_name")),
                    "url": _safe_url(wb.get("url")),
                    "label": _optional_str(wb.get("label")) or repo,
                    "classification": _optional_str(wb.get("classification")) or "unknown",
                    "classification_evidence": {
                        "prefix_matches": _safe_list(wb.get("prefix_matches")),
                        "topic_status": "matched" if wb.get("topic_match") else "missing",
                        "identity_files": wb.get("identity_files") if isinstance(wb.get("identity_files"), dict) else {},
                    },
                    "owner_confidence": _owner_confidence(wb),
                    "prefix_matched": _safe_list(wb.get("prefix_matches")),
                    "topic_status": "matched" if wb.get("topic_match") else "missing",
                    "template": template,
                    "artifact_counts": dict(sorted(counts_by_type.items())),
                    "prd_funnel_status": {key: prd_status_counts.get(key, 0) for key in ("draft", "published", "approved", "rejected")},
                    "ai_pr_counts": {"known_ai": ai_counts.get("known_ai", 0), "suspected_ai": ai_counts.get("suspected_ai", 0)},
                    "stale_findings": {
                        "stale_draft_count": _safe_int(metric.get("stale_draft_count")),
                        "stale_published_count": _safe_int(metric.get("stale_published_count")),
                    },
                    "data_quality": data_quality,
                    "detail": {
                        "source_evidence": {
                            "identity_files": wb.get("identity_files") if isinstance(wb.get("identity_files"), dict) else {},
                            "prefix_matches": _safe_list(wb.get("prefix_matches")),
                            "topics": _safe_list(wb.get("topics")),
                            "classification": _optional_str(wb.get("classification")),
                        },
                        "template_evidence": {
                            "current": template.get("template_version"),
                            "latest": template.get("latest_template_version"),
                            "drift_status": template.get("drift_status"),
                        },
                        "findings": [_finding_item(finding) for finding in wb_findings],
                    },
                }
            )
        )
    return sorted(rows, key=lambda row: row["repo"])


def _ai_prs_payload(prs: list[dict[str, Any]]) -> dict[str, Any]:
    known = [_pr_row(pr) for pr in prs if pr.get("classification") == "known_ai"]
    suspected = [_pr_row(pr) for pr in prs if pr.get("classification") == "suspected_ai"]
    return {
        "known_count": len(known),
        "suspected_count": len(suspected),
        "known": sorted(known, key=lambda row: (row.get("repo", ""), row.get("number", 0))),
        "suspected": sorted(suspected, key=lambda row: (row.get("repo", ""), row.get("number", 0))),
    }


def _pr_row(pr: dict[str, Any]) -> dict[str, Any]:
    repo = pr.get("repo") if isinstance(pr.get("repo"), dict) else {}
    reasons = [_reason_row(reason) for reason in _dict_rows(pr.get("reasons"))]
    row = {
        "id": _optional_str(pr.get("id")),
        "number": _safe_int(pr.get("number")),
        "title": _optional_str(pr.get("title")) or "",
        "url": _safe_url(pr.get("url")),
        "repo": _optional_str(repo.get("full_name") or repo.get("name")),
        "state": _optional_str(pr.get("state")) or "unknown",
        "classification": _optional_str(pr.get("classification")) or "unknown",
        "confidence": _safe_int(pr.get("confidence")),
        "reasons": reasons,
        "agent_family": _optional_str(pr.get("agent_family")) or _infer_agent_family(pr, reasons),
        "created_at": _optional_str(pr.get("created_at")),
        "updated_at": _optional_str(pr.get("updated_at")),
        "merged_at": _optional_str(pr.get("merged_at")),
    }
    return _redact_data(row)


def _reason_row(reason: dict[str, Any]) -> dict[str, Any]:
    return _redact_data(
        {
            "code": _optional_str(reason.get("code")) or "unknown",
            "field": _optional_str(reason.get("field")),
            "score": _safe_int(reason.get("score")),
            "message": _optional_str(reason.get("message")) or _optional_str(reason.get("description")) or "Reason recorded.",
            "match": _optional_str(reason.get("match") or reason.get("value")),
        }
    )


def _artifacts_epics_payload(artifacts: list[dict[str, Any]], prd_coverage: list[dict[str, Any]], epic_rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_type = Counter(_optional_str(artifact.get("artifact_type")) or "unknown" for artifact in artifacts)
    by_status = Counter(_optional_str(artifact.get("status")) or "unknown" for artifact in artifacts)
    tier_counts = Counter(_optional_str(row.get("tier")) or "unknown" for row in epic_rows)
    artifact_rows = []
    for artifact in artifacts:
        artifact_rows.append(
            _redact_data(
                {
                    "workbench_repo": _optional_str(artifact.get("workbench_repo")),
                    "path": _optional_str(artifact.get("path")),
                    "artifact_type": _optional_str(artifact.get("artifact_type")) or "unknown",
                    "id": _optional_str(artifact.get("id")),
                    "title": _optional_str(artifact.get("title")),
                    "status": _optional_str(artifact.get("status")) or "unknown",
                    "created_at": _optional_str(artifact.get("created_at")),
                    "target_repos": _safe_list(artifact.get("target_repos")),
                    "stale": bool(artifact.get("stale")),
                    "data_quality": artifact.get("data_quality") if isinstance(artifact.get("data_quality"), dict) else {},
                }
            )
        )
    return {
        "counts_by_type": dict(sorted(by_type.items())),
        "counts_by_status": dict(sorted(by_status.items())),
        "epic_evidence_counts": dict(sorted(tier_counts.items())),
        "artifact_rows": sorted(artifact_rows, key=lambda row: (row.get("workbench_repo") or "", row.get("path") or "")),
        "prd_coverage": [_redact_data(row) for row in prd_coverage],
        "epic_evidence": [_redact_data(row) for row in epic_rows],
    }


def _data_quality_payload(findings: list[dict[str, Any]], global_warnings: list[dict[str, Any]], workbench_rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_type = Counter(_optional_str(finding.get("type")) or "unknown" for finding in findings)
    by_severity = Counter(_optional_str(finding.get("severity")) or "warning" for finding in findings)
    for warning in global_warnings:
        by_type[warning["type"]] += 1
        by_severity[warning.get("severity", "warning")] += 1
    if by_severity.get("error", 0):
        status = "error"
    elif by_type:
        status = "warnings"
    else:
        status = "clean"
    badges = ["clean"] if status == "clean" else [f"{severity}:{count}" for severity, count in sorted(by_severity.items())]
    return {
        "status": status,
        "status_label": STATUS_LABELS.get(status, status.title()),
        "finding_count": sum(by_type.values()),
        "counts_by_type": dict(sorted(by_type.items())),
        "counts_by_severity": dict(sorted(by_severity.items())),
        "badges": badges,
        "workbench_states": [{"repo": row["repo"], "status": row["data_quality"]["status"], "finding_count": row["data_quality"]["finding_count"]} for row in workbench_rows],
    }


def _adoption_highlights(artifacts: list[dict[str, Any]], prs: list[dict[str, Any]], template_rows: list[dict[str, Any]], workbench_rows: list[dict[str, Any]]) -> dict[str, Any]:
    timeline = Counter()
    heatmap: dict[str, Counter[str]] = defaultdict(Counter)
    for artifact in artifacts:
        month = _month_key(artifact.get("created_at"))
        if month:
            timeline[month] += 1
        artifact_type = _optional_str(artifact.get("artifact_type")) or "unknown"
        status = _optional_str(artifact.get("status")) or "unknown"
        heatmap[artifact_type][status] += 1
    pr_trend: dict[str, Counter[str]] = defaultdict(Counter)
    for pr in prs:
        month = _month_key(pr.get("created_at") or pr.get("updated_at"))
        classification = _optional_str(pr.get("classification")) or "unknown"
        if month and classification in {"known_ai", "suspected_ai"}:
            pr_trend[month][classification] += 1
    template_summary = _template_summary(template_rows)
    improved = _most_improved(workbench_rows)
    return {
        "workbench_timeline": [{"month": month, "artifact_count": count} for month, count in sorted(timeline.items())],
        "artifact_creation_heatmap": [
            {"artifact_type": artifact_type, "statuses": dict(sorted(counter.items()))} for artifact_type, counter in sorted(heatmap.items())
        ],
        "ai_pr_trend_by_month": [
            {"month": month, "known_ai": counter.get("known_ai", 0), "suspected_ai": counter.get("suspected_ai", 0)} for month, counter in sorted(pr_trend.items())
        ],
        "template_upgrade_progress": template_summary,
        "most_improved_workbench": improved,
    }


def _most_improved(workbench_rows: list[dict[str, Any]]) -> dict[str, Any]:
    best: dict[str, Any] | None = None
    for row in workbench_rows:
        stale = row.get("stale_findings") if isinstance(row.get("stale_findings"), dict) else {}
        previous = stale.get("previous_stale_finding_count")
        current = _safe_int(stale.get("stale_draft_count")) + _safe_int(stale.get("stale_published_count"))
        if previous is None:
            continue
        reduction = _safe_int(previous) - current
        if best is None or reduction > best["reduced_stale_findings"]:
            best = {"repo": row["repo"], "reduced_stale_findings": reduction}
    return best or {"repo": None, "reduced_stale_findings": 0, "note": "No prior stale-finding baseline in precomputed data."}


def _filter_options(workbench_rows: list[dict[str, Any]], artifacts: list[dict[str, Any]], prs: list[dict[str, Any]]) -> dict[str, Any]:
    target_repos = set()
    for artifact in artifacts:
        target_repos.update(_safe_list(artifact.get("target_repos")))
    for pr in prs:
        repo = pr.get("repo") if isinstance(pr.get("repo"), dict) else {}
        if repo.get("name"):
            target_repos.add(str(repo["name"]))
        if repo.get("full_name"):
            target_repos.add(str(repo["full_name"]))
    return {
        "workbenches": [row["repo"] for row in workbench_rows],
        "artifact_types": sorted({_optional_str(artifact.get("artifact_type")) or "unknown" for artifact in artifacts}),
        "target_repos": sorted(target_repos),
    }


def _template_row(row: dict[str, Any]) -> dict[str, Any]:
    drift = _optional_str(row.get("drift_status")) or "unknown"
    return _redact_data(
        {
            "workbench_repo": _optional_str(row.get("workbench_repo")),
            "template_version": _optional_str(row.get("template_version")),
            "latest_template_version": _optional_str(row.get("latest_template_version")),
            "drift_status": drift,
            "status_label": STATUS_LABELS.get(drift, drift.title()),
            "days_since_stamped_or_upgraded": row.get("days_since_stamped_or_upgraded"),
            "graphify_coverage": row.get("graphify_coverage") if isinstance(row.get("graphify_coverage"), dict) else {},
            "precision_mode": _optional_str(row.get("precision_mode")),
            "graphify_mode": _optional_str(row.get("graphify_mode")),
            "data_quality": row.get("data_quality") if isinstance(row.get("data_quality"), dict) else {},
        }
    )


def _template_summary(template_rows: list[dict[str, Any]]) -> dict[str, Any]:
    counts = Counter(_optional_str(row.get("drift_status")) or "unknown" for row in template_rows)
    total = len(template_rows)
    current = counts.get("current", 0)
    return {"total": total, "current": current, "behind": counts.get("behind", 0), "unknown": counts.get("unknown", 0), "current_ratio": round(current / total, 4) if total else 0.0}


def _action_required(findings: list[dict[str, Any]], global_warnings: list[dict[str, Any]], artifact_paths: set[str], days: int | None) -> list[dict[str, Any]]:
    items = [_finding_item(warning) for warning in global_warnings]
    for finding in findings:
        kind = _optional_str(finding.get("type")) or "unknown"
        if kind not in FINDING_TYPES_IN_ACTION_REQUIRED and _optional_str(finding.get("severity")) not in {"error", "warning"}:
            continue
        artifact_path = _optional_str(finding.get("artifact_path"))
        if days is not None and artifact_path and artifact_paths and artifact_path not in artifact_paths:
            continue
        item = _finding_item(finding)
        if item not in items:
            items.append(item)
    return sorted(items, key=lambda item: (0 if item.get("severity") == "error" else 1, item.get("type") or "", item.get("workbench_repo") or ""))


def _finding_item(finding: dict[str, Any]) -> dict[str, Any]:
    kind = _optional_str(finding.get("type")) or "unknown"
    return _redact_data(
        {
            "type": kind,
            "severity": _optional_str(finding.get("severity")) or "warning",
            "status_label": STATUS_LABELS.get(_optional_str(finding.get("severity")) or "warning", "Warning"),
            "workbench_repo": _optional_str(finding.get("workbench_repo")),
            "artifact_path": _optional_str(finding.get("artifact_path")),
            "repo": _optional_str(finding.get("repo")),
            "message": _optional_str(finding.get("message")) or kind.replace("_", " ").title(),
            "evidence": finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {},
            "target": _target_for_finding(kind),
        }
    )


def _target_for_finding(kind: str) -> str:
    if "template" in kind:
        return "#template-health"
    if "ledger" in kind or "stale" in kind:
        return "#workbenches"
    if "pr_attribution" in kind:
        return "#ai-prs"
    return "#data-quality"


def _combined_findings(inventory: dict[str, Any], pr_output: dict[str, Any], analytics: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for source in (inventory, pr_output, analytics):
        for finding in _dict_rows(source.get("findings")):
            result.append(_redact_data(finding))
    for row in _dict_rows(analytics.get("template_health")):
        if row.get("drift_status") == "behind":
            result.append(
                {
                    "severity": "warning",
                    "type": "template_drift",
                    "workbench_repo": _optional_str(row.get("workbench_repo")),
                    "message": "Workbench template version is behind the configured latest template version.",
                    "evidence": {"current": row.get("template_version"), "latest": row.get("latest_template_version")},
                }
            )
        if row.get("drift_status") == "unknown":
            result.append(
                {
                    "severity": "warning",
                    "type": "missing_template_version",
                    "workbench_repo": _optional_str(row.get("workbench_repo")),
                    "message": "Workbench template version is missing or cannot be compared.",
                    "evidence": {"latest": row.get("latest_template_version")},
                }
            )
    return _redact_data(result)


def _global_warnings(config: EffectiveConfig, last_fetched_at: str | None, reference_now: datetime) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    fetched_dt = _parse_datetime(last_fetched_at)
    if fetched_dt is not None:
        age_hours = (reference_now - fetched_dt).total_seconds() / 3600
        if age_hours > config.stale_scan_hours:
            warnings.append(
                {
                    "severity": "warning",
                    "type": "scan_stale",
                    "message": "Generated scan data is older than the configured stale scan threshold.",
                    "evidence": {"last_fetched_at": last_fetched_at, "age_hours": round(age_hours, 2), "threshold_hours": config.stale_scan_hours},
                }
            )
    return warnings


def _row_quality(findings: list[dict[str, Any]], global_warnings: list[dict[str, Any]]) -> dict[str, Any]:
    by_type = Counter(_optional_str(finding.get("type")) or "unknown" for finding in findings)
    by_severity = Counter(_optional_str(finding.get("severity")) or "warning" for finding in findings)
    for warning in global_warnings:
        by_type[warning["type"]] += 1
        by_severity[warning.get("severity", "warning")] += 1
    if by_severity.get("error", 0):
        status = "error"
    elif by_type:
        status = "warnings"
    else:
        status = "clean"
    badges = ["clean"] if status == "clean" else [f"{severity}:{count}" for severity, count in sorted(by_severity.items())]
    return {"status": status, "status_label": STATUS_LABELS.get(status, status.title()), "finding_count": sum(by_type.values()), "badges": badges, "finding_types": sorted(by_type)}


def _epic_in_window(row: dict[str, Any], artifact_paths: set[str], prs: list[dict[str, Any]], days: int | None) -> bool:
    if days is None:
        return True
    prd_path = _optional_str(row.get("prd_path"))
    if prd_path and prd_path in artifact_paths:
        return True
    included_urls = {_optional_str(pr.get("url")) for pr in prs if _optional_str(pr.get("url"))}
    for url in _safe_list(row.get("pr_urls")):
        if url in included_urls:
            return True
    return False


def _in_window(row: dict[str, Any], date_fields: Iterable[str], reference_now: datetime, days: int | None) -> bool:
    if days is None:
        return True
    cutoff = reference_now - timedelta(days=days)
    for field in date_fields:
        value = _parse_datetime(row.get(field))
        if value is not None and value >= cutoff:
            return True
    return False


def _latest_datetime(*sources: dict[str, Any]) -> datetime | None:
    values = [_parse_datetime(value) for source in sources for value in (source.get("fetched_at"), source.get("generated_at"), source.get("inventory_fetched_at"), source.get("prs_fetched_at"))]
    valid = [value for value in values if value is not None]
    return max(valid) if valid else None


def _last_fetched_at(inventory: dict[str, Any], pr_output: dict[str, Any], analytics: dict[str, Any]) -> str | None:
    latest = _latest_datetime(inventory, pr_output, analytics)
    return _isoformat_z(latest) if latest else None


def _coerce_datetime(value: str | datetime | None) -> datetime | None:
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    return _parse_datetime(value)


def _parse_datetime(value: Any) -> datetime | None:
    text = _optional_str(value)
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        try:
            parsed = datetime.fromisoformat(normalized + "T00:00:00+00:00")
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _isoformat_z(value: datetime) -> str:
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _month_key(value: Any) -> str | None:
    parsed = _parse_datetime(value)
    if parsed is None:
        return None
    return f"{parsed.year:04d}-{parsed.month:02d}"


def _owner_confidence(wb: dict[str, Any]) -> str:
    classification = _optional_str(wb.get("classification"))
    if classification == "verified_workbench":
        return "high"
    if classification == "probable_workbench":
        return "medium"
    return "low"


def _pr_workbench_repos(pr: dict[str, Any]) -> list[str]:
    repo = pr.get("repo") if isinstance(pr.get("repo"), dict) else {}
    return _safe_list(repo.get("workbench_repos"))


def _infer_agent_family(pr: dict[str, Any], reasons: list[dict[str, Any]]) -> str | None:
    values: list[str] = []
    for key in ("title", "head_branch"):
        value = _optional_str(pr.get(key))
        if value:
            values.append(value)
    for reason in reasons:
        values.extend(_optional_str(reason.get(key)) or "" for key in ("message", "match", "code"))
    text = " ".join(values).lower()
    for family in ("codex", "claude", "ralph", "devin"):
        if family in text:
            return family
    return None


def _safe_url(value: Any) -> str | None:
    text = _optional_str(value)
    if not text:
        return None
    parsed = urlparse(text)
    if parsed.scheme in {"http", "https"}:
        return text
    return None


def _dict_rows(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _safe_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if item is not None]
    if value is None:
        return []
    return [str(value)]


def _safe_int(value: Any) -> int:
    try:
        if value is None:
            return 0
        return int(value)
    except (TypeError, ValueError):
        return 0


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _redact_text(text: str) -> str:
    redacted = text
    for _name, pattern in SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def _redact_data(value: Any) -> Any:
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, list):
        return [_redact_data(item) for item in value]
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if key_text in {"raw_snapshots", "body_excerpt", "commit_message_excerpts", "commit_authors", "author", "api_usage", "content"}:
                continue
            redacted[key_text] = _redact_data(item)
        return redacted
    return value


def _json_for_html(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True).replace("</", "<\\/")


def _dashboard_html(data: dict[str, Any]) -> str:
    json_payload = _json_for_html(data)
    org = html.escape(_optional_str(data.get("org")) or "Workbench Lens")
    last_fetched = html.escape(_optional_str(data.get("last_fetched_at")) or "unknown")
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Workbench Lens dashboard</title>
  <link rel="stylesheet" href="assets/styles.css">
</head>
<body>
  <header class="hero">
    <p class="eyebrow">Workbench Lens local report</p>
    <h1>{org}</h1>
    <p><strong>Last fetched:</strong> <time id="last-fetched">{last_fetched}</time></p>
    <fieldset class="window-toggle" aria-label="Dashboard time window">
      <legend>Time window</legend>
      <label><input data-window-toggle type="radio" name="window" value="last_90_days" checked> Last 90 days</label>
      <label><input data-window-toggle type="radio" name="window" value="all_time"> All time</label>
    </fieldset>
    <nav aria-label="Dashboard sections">
      <a href="#action-required">Action required</a>
      <a href="#overview">Overview</a>
      <a href="#lifecycle-funnel">Lifecycle funnel</a>
      <a href="#workbenches">Workbenches</a>
      <a href="#ai-prs">AI PRs</a>
      <a href="#artifacts-epics">Artifacts and epics</a>
      <a href="#template-health">Template health</a>
      <a href="#data-quality">Data quality</a>
      <a href="#adoption-highlights">Adoption highlights</a>
    </nav>
  </header>
  <main>
    <section id="action-required"><h2>Action required</h2><div data-render="action-required"></div></section>
    <section id="overview"><h2>Overview</h2><div class="scorecards" data-render="scorecards"></div></section>
    <section id="lifecycle-funnel"><h2>Lifecycle funnel</h2><div data-render="funnel"></div></section>
    <section id="workbenches"><h2>Workbenches</h2><div data-render="workbench-filters"></div><table aria-label="Workbench table"><thead><tr><th>Repo</th><th>Classification</th><th>Template</th><th>Artifacts</th><th>PRD funnel</th><th>AI PRs</th><th>Data quality</th></tr></thead><tbody data-render="workbench-table"></tbody></table></section>
    <section id="ai-prs"><h2>AI PRs</h2><div data-render="ai-prs"></div></section>
    <section id="artifacts-epics"><h2>Artifacts and epics</h2><div data-render="artifacts-epics"></div></section>
    <section id="template-health"><h2>Template health</h2><div data-render="template-health"></div></section>
    <section id="data-quality"><h2>Data quality</h2><div data-render="data-quality"></div></section>
    <section id="adoption-highlights"><h2>Adoption highlights</h2><div data-render="adoption-highlights"></div></section>
  </main>
  <script type="application/json" id="dashboard-data">{json_payload}</script>
  <script src="assets/dashboard.js"></script>
</body>
</html>
"""


def _dashboard_js() -> str:
    return r"""
(() => {
  const DATA = JSON.parse(document.getElementById('dashboard-data').textContent);
  const $ = (selector) => document.querySelector(selector);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const statusLabel = (status) => `<span class="status-label status-${esc(status || 'unknown')}">${esc(labelFor(status))}</span>`;
  const badge = (text) => `<span class="badge">${esc(text)}</span>`;
  const labelFor = (status) => ({clean:'Clean', warnings:'Warning', warning:'Warning', error:'Error', behind:'Behind', current:'Current', unknown:'Unknown'}[status] || String(status || 'Unknown'));
  const link = (href, text) => href ? `<a href="${esc(href)}">${esc(text)}</a>` : esc(text);
  const windowData = () => DATA.windows[document.querySelector('input[name="window"]:checked')?.value || DATA.default_window];

  function renderScorecards(windowPayload) {
    $('[data-render="scorecards"]').innerHTML = windowPayload.overview.scorecards.map((card) => `
      <a class="scorecard" href="${esc(card.target)}">
        <span>${esc(card.label)}</span>
        <strong>${esc(card.display)}</strong>
        ${card.warnings?.length ? `<small>Warnings: ${card.warnings.map(esc).join(', ')}</small>` : '<small>No blocking warning</small>'}
      </a>`).join('');
  }

  function renderActionRequired(windowPayload) {
    const items = windowPayload.action_required.items;
    $('[data-render="action-required"]').innerHTML = items.length ? `<ul class="action-list">${items.map((item) => `
      <li>${statusLabel(item.severity)} <a href="${esc(item.target)}">${esc(item.type)}</a> — ${esc(item.message)} ${item.workbench_repo ? badge(item.workbench_repo) : ''}</li>`).join('')}</ul>` : '<p>No action-required findings in this window.</p>';
  }

  function renderFunnel(windowPayload) {
    const rows = windowPayload.lifecycle_funnel.stages.map((stage) => `<tr><th scope="row">${esc(stage.label)}</th><td>${stage.count}</td><td>${stage.conversion_from_previous == null ? 'n/a' : `${Math.round(stage.conversion_from_previous * 100)}%`}</td><td><span class="bar" style="--value:${Math.max(stage.count, 1)}"></span><span>${esc(stage.label)} count ${stage.count}</span></td></tr>`).join('');
    $('[data-render="funnel"]').innerHTML = `<table aria-label="Lifecycle funnel"><thead><tr><th>Stage</th><th>Count</th><th>Conversion</th><th>Visual with text</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function renderWorkbenches(windowPayload) {
    const filters = windowPayload.workbenches.filters;
    $('[data-render="workbench-filters"]').innerHTML = `<label>Workbench filter <select aria-label="Workbench filter"><option>All workbenches</option>${filters.workbenches.map((repo) => `<option>${esc(repo)}</option>`).join('')}</select></label> <label>Artifact type <select aria-label="Artifact type filter"><option>All artifact types</option>${filters.artifact_types.map((type) => `<option>${esc(type)}</option>`).join('')}</select></label>`;
    $('[data-render="workbench-table"]').innerHTML = windowPayload.workbenches.rows.map((row) => `<tr>
      <th scope="row">${link(row.url, row.repo)}<details><summary>Evidence</summary><pre>${esc(JSON.stringify(row.detail, null, 2))}</pre></details></th>
      <td>${esc(row.classification)}<br><small>Owner confidence: ${esc(row.owner_confidence)}; topic ${esc(row.topic_status)}</small></td>
      <td>${statusLabel(row.template.drift_status)}<br><small>${esc(row.template.template_version || 'missing')} → ${esc(row.template.latest_template_version || 'unknown')}</small></td>
      <td>${Object.entries(row.artifact_counts).map(([key, value]) => badge(`${key}: ${value}`)).join(' ') || '0'}</td>
      <td>${Object.entries(row.prd_funnel_status).map(([key, value]) => badge(`${key}: ${value}`)).join(' ')}</td>
      <td>${badge(`known: ${row.ai_pr_counts.known_ai}`)} ${badge(`suspected: ${row.ai_pr_counts.suspected_ai}`)}</td>
      <td>${statusLabel(row.data_quality.status)}<br><small>${esc(row.data_quality.finding_types.join(', ') || 'clean')}</small></td>
    </tr>`).join('');
  }

  function renderPrTable(title, rows) {
    return `<h3>${esc(title)}</h3>${rows.length ? `<table aria-label="${esc(title)}"><thead><tr><th>PR</th><th>Repo</th><th>State</th><th>Confidence</th><th>Reasons</th><th>Agent</th><th>Dates</th></tr></thead><tbody>${rows.map((row) => `<tr><th scope="row">${link(row.url, `#${row.number} ${row.title}`)}</th><td>${esc(row.repo)}</td><td>${esc(row.state)}</td><td>${row.confidence}</td><td>${row.reasons.map((reason) => badge(`${reason.code}: ${reason.message}`)).join(' ')}</td><td>${esc(row.agent_family || 'unknown')}</td><td>${esc(row.created_at || '')}${row.merged_at ? `<br>Merged ${esc(row.merged_at)}` : ''}</td></tr>`).join('')}</tbody></table>` : '<p>No rows.</p>'}`;
  }

  function renderAiPrs(windowPayload) {
    $('[data-render="ai-prs"]').innerHTML = `<p>Known AI PRs and suspected AI PRs stay separate by design.</p>${renderPrTable('Known AI PRs', windowPayload.ai_prs.known)}${renderPrTable('Suspected AI PRs', windowPayload.ai_prs.suspected)}`;
  }

  function renderArtifacts(windowPayload) {
    const data = windowPayload.artifacts_epics;
    const artifacts = data.artifact_rows.slice(0, 200).map((row) => `<tr><td>${esc(row.workbench_repo)}</td><td>${esc(row.artifact_type)}</td><td>${esc(row.status)}</td><td>${esc(row.id || '')}</td><td>${esc(row.path || '')}</td><td>${statusLabel(row.data_quality?.status || 'clean')}</td></tr>`).join('');
    $('[data-render="artifacts-epics"]').innerHTML = `<p>${Object.entries(data.counts_by_type).map(([key, value]) => badge(`${key}: ${value}`)).join(' ')}</p><p>Epic tiers: ${Object.entries(data.epic_evidence_counts).map(([key, value]) => badge(`${key}: ${value}`)).join(' ')}</p><table aria-label="Artifact metadata"><thead><tr><th>Workbench</th><th>Type</th><th>Status</th><th>ID</th><th>Path</th><th>Quality</th></tr></thead><tbody>${artifacts}</tbody></table>`;
  }

  function renderTemplateHealth(windowPayload) {
    const rows = windowPayload.template_health.rows.map((row) => `<tr><th scope="row">${esc(row.workbench_repo)}</th><td>${statusLabel(row.drift_status)}</td><td>${esc(row.template_version || 'missing')}</td><td>${esc(row.latest_template_version || 'unknown')}</td><td>${esc(row.days_since_stamped_or_upgraded ?? 'unknown')}</td></tr>`).join('');
    $('[data-render="template-health"]').innerHTML = `<p>${Object.entries(windowPayload.template_health.summary).map(([key, value]) => badge(`${key}: ${value}`)).join(' ')}</p><table aria-label="Template health"><thead><tr><th>Workbench</th><th>Status</th><th>Current</th><th>Latest</th><th>Age days</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function renderDataQuality(windowPayload) {
    const dq = windowPayload.data_quality;
    $('[data-render="data-quality"]').innerHTML = `<p>${statusLabel(dq.status)} ${dq.badges.map(badge).join(' ')}</p><table aria-label="Data quality findings"><thead><tr><th>Type</th><th>Count</th></tr></thead><tbody>${Object.entries(dq.counts_by_type).map(([type, count]) => `<tr><th scope="row">${esc(type)}</th><td>${count}</td></tr>`).join('')}</tbody></table>`;
  }

  function renderAdoption(windowPayload) {
    const h = windowPayload.adoption_highlights;
    $('[data-render="adoption-highlights"]').innerHTML = `<h3>Workbench timeline</h3><p>${h.workbench_timeline.map((row) => badge(`${row.month}: ${row.artifact_count}`)).join(' ') || 'No timeline data.'}</p><h3>Artifact creation heatmap</h3><p>${h.artifact_creation_heatmap.map((row) => badge(`${row.artifact_type}: ${JSON.stringify(row.statuses)}`)).join(' ') || 'No heatmap data.'}</p><h3>AI PR trend by month</h3><p>${h.ai_pr_trend_by_month.map((row) => badge(`${row.month}: known ${row.known_ai}, suspected ${row.suspected_ai}`)).join(' ') || 'No AI PR trend data.'}</p><h3>Template upgrade progress</h3><p>${Object.entries(h.template_upgrade_progress).map(([key, value]) => badge(`${key}: ${value}`)).join(' ')}</p><h3>Most improved workbench</h3><p>${esc(h.most_improved_workbench.repo || h.most_improved_workbench.note)}</p>`;
  }

  function render() {
    const current = windowData();
    renderActionRequired(current);
    renderScorecards(current);
    renderFunnel(current);
    renderWorkbenches(current);
    renderAiPrs(current);
    renderArtifacts(current);
    renderTemplateHealth(current);
    renderDataQuality(current);
    renderAdoption(current);
  }

  document.querySelectorAll('[data-window-toggle]').forEach((control) => control.addEventListener('change', render));
  render();
})();
""".strip() + "\n"


def _dashboard_css() -> str:
    return r"""
:root { color-scheme: light; --bg:#f7f7f3; --panel:#ffffff; --ink:#1d2428; --muted:#5c686f; --line:#d9e0e3; --accent:#1f6feb; --warning:#a15c00; --error:#b42318; --clean:#137333; }
* { box-sizing: border-box; }
body { margin:0; font:16px/1.45 system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color:var(--ink); background:var(--bg); }
.hero { padding:2rem; background:#102030; color:white; }
.hero a { color:white; }
.eyebrow { text-transform:uppercase; letter-spacing:.12em; font-size:.8rem; opacity:.8; }
nav { display:flex; gap:.75rem; flex-wrap:wrap; margin-top:1rem; }
nav a, .scorecard { border:1px solid var(--line); border-radius:.75rem; padding:.65rem .8rem; background:rgba(255,255,255,.12); text-decoration:none; }
main { padding:1.5rem; display:grid; gap:1.25rem; }
section { background:var(--panel); border:1px solid var(--line); border-radius:1rem; padding:1rem; box-shadow:0 1px 2px rgba(0,0,0,.04); }
.scorecards { display:grid; grid-template-columns:repeat(auto-fit,minmax(14rem,1fr)); gap:.75rem; }
.scorecard { display:grid; color:var(--ink); background:var(--panel); min-height:8rem; }
.scorecard strong { font-size:2rem; }
table { width:100%; border-collapse:collapse; margin:.75rem 0; }
th, td { border-bottom:1px solid var(--line); padding:.6rem; text-align:left; vertical-align:top; }
th { font-weight:700; }
select, input, button, summary, a { font:inherit; }
select, input[type="radio"] { margin:.35rem; }
.status-label, .badge { display:inline-flex; align-items:center; gap:.25rem; border-radius:999px; border:1px solid var(--line); padding:.1rem .45rem; margin:.1rem; font-size:.85rem; }
.status-label::before { content:"●"; }
.status-clean::before, .status-current::before { color:var(--clean); }
.status-warnings::before, .status-warning::before, .status-behind::before, .status-unknown::before { color:var(--warning); }
.status-error::before { color:var(--error); }
.bar { display:inline-block; min-width:1rem; width:calc(var(--value) * .6rem); height:.65rem; background:var(--accent); margin-right:.5rem; vertical-align:middle; }
.action-list { display:grid; gap:.45rem; padding-left:1.25rem; }
pre { white-space:pre-wrap; max-width:70rem; overflow:auto; background:#f1f4f6; padding:.75rem; border-radius:.5rem; }
@media (prefers-reduced-motion: reduce) { * { scroll-behavior:auto !important; } }
""".strip() + "\n"
