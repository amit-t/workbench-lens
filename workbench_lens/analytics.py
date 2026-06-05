"""Artifact, epic, and health analytics for WBL-PRD-003.

The reducer consumes WBL-PRD-001 inventory JSON and WBL-PRD-002 PR JSON. It
optionally fetches artifact files from verified workbench repositories when the
inventory JSON does not already contain a cached ``artifact_files`` collection.
Artifact bodies are parsed for metadata only and are never copied to output.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from statistics import median
from typing import Any, Iterable, Protocol
from urllib.parse import urlparse

from .config import EffectiveConfig

ARTIFACT_ROOTS = (
    "product/context-library/epics/",
    "product/outputs/prds/",
    "design/outputs/screens/",
    "design/outputs/handoffs/",
    "engineering/outputs/specs/",
    "engineering/outputs/tdd/",
    "engineering/outputs/erd/",
    "engineering/outputs/adrs/",
    "qa/outputs/bdd/",
    "qa/outputs/test-plan/",
    "qa/outputs/test-cases/",
    "qa/outputs/test-spec/",
    "qa/outputs/test-erd/",
)

ARTIFACT_TYPE_BY_ROOT = {
    "product/context-library/epics/": "epic",
    "product/outputs/prds/": "prd",
    "design/outputs/screens/": "design",
    "design/outputs/handoffs/": "design",
    "engineering/outputs/specs/": "eng_spec",
    "engineering/outputs/tdd/": "tdd",
    "engineering/outputs/erd/": "erd",
    "engineering/outputs/adrs/": "adr",
    "qa/outputs/bdd/": "bdd",
    "qa/outputs/test-plan/": "test_plan",
    "qa/outputs/test-cases/": "test_cases",
    "qa/outputs/test-spec/": "test_spec",
    "qa/outputs/test-erd/": "test_erd",
}

STATUSES = ("draft", "published", "approved", "rejected", "unknown")
FUNNEL_STATUSES = ("draft", "published", "approved", "rejected")
DRAFT_PRODUCING_TYPES = {"prd", "design", "eng_spec", "tdd", "bdd", "test_plan", "test_cases", "test_spec"}
PLANNING_COVERAGE_TYPES = ("design", "eng_spec", "tdd", "bdd", "test_plan", "test_cases", "test_spec", "ralph_plan")
AI_PR_CLASSIFICATIONS = {"known_ai", "suspected_ai"}
_TOKEN_PATTERNS = [
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?i)\b(token|password|secret|api[_-]?key)\s*[:=]\s*[^\s]+"),
]


class ArtifactClientProtocol(Protocol):
    def list_repo_directory(self, org: str, repo: str, path: str, ref: str | None = None) -> list[dict[str, Any]]: ...

    def get_repo_text(self, org: str, repo: str, path: str, ref: str | None = None) -> str | None: ...


@dataclass(slots=True)
class LedgerEntry:
    stage: str
    path: str | None = None
    artifact_id: str | None = None
    reason: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Artifact:
    workbench_repo: str
    workbench_full_name: str | None
    path: str
    artifact_type: str
    raw_artifact_type: str | None
    metadata: dict[str, Any]
    artifact_id: str | None
    title: str | None
    status: str
    target_repos: list[str]
    precision_mode: str | None
    grilled: Any
    grill_resolved: bool
    created_at: str | None
    created_dt: datetime | None
    age_days: int | None
    related_prd: str | None
    epic_id: str | None
    ledger_statuses: set[str] = field(default_factory=set)
    stale: bool = False
    findings: list[str] = field(default_factory=list)


def scan_analytics(
    config: EffectiveConfig,
    inventory: dict[str, Any],
    pr_output: dict[str, Any],
    *,
    client: ArtifactClientProtocol | None = None,
    fetched_at: str | None = None,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    """Compute WBL-PRD-003 analytics from inventory, artifact, and PR data."""

    org = config.org or _optional_str(inventory.get("org")) or _optional_str(pr_output.get("org"))
    if not org:
        raise ValueError("org is required")

    now_dt = _coerce_datetime(now) or datetime.now(UTC).replace(microsecond=0)
    generated_at = fetched_at or _isoformat_z(now_dt)

    working_inventory = _with_fetched_ledgers(org, inventory, client)
    workbenches = [wb for wb in working_inventory.get("workbenches", []) if isinstance(wb, dict)]
    registered_by_wb = _registered_repos_by_workbench(working_inventory)
    artifact_sources, artifact_source_mode = _artifact_sources(org, working_inventory, client)

    findings: list[dict[str, Any]] = []
    artifacts = _parse_artifacts(artifact_sources, workbenches, now_dt, findings)
    ledgers_by_wb = _ledgers_by_workbench(workbenches)
    _reconcile_ledgers(artifacts, ledgers_by_wb, findings)
    _evaluate_artifact_quality(artifacts, registered_by_wb, config, now_dt, findings)

    prds = [artifact for artifact in artifacts if artifact.artifact_type == "prd"]
    prs = [pr for pr in pr_output.get("pull_requests", []) if isinstance(pr, dict)]
    prd_coverage, epic_evidence = _prd_and_epic_evidence(prds, artifacts, prs, findings)
    workbench_metrics = _workbench_metrics(workbenches, artifacts, ledgers_by_wb, registered_by_wb, findings)
    artifact_metrics = [_artifact_metric(artifact) for artifact in sorted(artifacts, key=lambda item: (item.workbench_repo, item.path))]
    template_health = _template_health(config, workbenches, registered_by_wb, now_dt, findings)
    data_quality = _data_quality(findings)
    summary = _summary(workbenches, artifacts, prds, findings, epic_evidence, template_health, data_quality, artifact_source_mode)

    output = {
        "org": org,
        "generated_at": generated_at,
        "inventory_fetched_at": inventory.get("fetched_at"),
        "prs_fetched_at": pr_output.get("fetched_at"),
        "config_effective": config.to_json(),
        "summary": summary,
        "workbench_metrics": workbench_metrics,
        "artifact_metrics": artifact_metrics,
        "prd_coverage": prd_coverage,
        "epic_evidence": epic_evidence,
        "template_health": template_health,
        "findings": findings,
        "data_quality": data_quality,
    }
    return _redact_data(output)


def _with_fetched_ledgers(org: str, inventory: dict[str, Any], client: ArtifactClientProtocol | None) -> dict[str, Any]:
    if client is None:
        return inventory
    copied = dict(inventory)
    copied_workbenches: list[dict[str, Any]] = []
    for wb in inventory.get("workbenches", []):
        if not isinstance(wb, dict):
            continue
        row = dict(wb)
        if row.get("classification") == "verified_workbench":
            owner, repo = _owner_repo(row, org)
            ref = _optional_str(row.get("default_branch"))
            for stage in ("approved", "published", "rejected"):
                if stage in row and row.get(stage) is not None:
                    continue
                text = client.get_repo_text(owner, repo, f".workbench-state/{stage}.json", ref=ref)
                row[stage] = _parse_json_object(text) if text is not None else {"entries": []}
        copied_workbenches.append(row)
    copied["workbenches"] = copied_workbenches
    return copied


def _artifact_sources(
    org: str, inventory: dict[str, Any], client: ArtifactClientProtocol | None
) -> tuple[list[dict[str, Any]], str]:
    cached = inventory.get("artifact_files")
    if "artifact_files" in inventory and isinstance(cached, list):
        return [item for item in cached if isinstance(item, dict)], "cached_inventory"
    if client is None:
        return [], "missing"
    return _fetch_artifact_sources(org, inventory, client), "fetched"


def _fetch_artifact_sources(org: str, inventory: dict[str, Any], client: ArtifactClientProtocol) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    for wb in inventory.get("workbenches", []):
        if not isinstance(wb, dict) or wb.get("classification") != "verified_workbench":
            continue
        owner, repo = _owner_repo(wb, org)
        ref = _optional_str(wb.get("default_branch"))
        for root in ARTIFACT_ROOTS:
            for entry in _walk_directory(client, owner, repo, root, ref):
                path = _optional_str(entry.get("path"))
                if not path:
                    continue
                text = client.get_repo_text(owner, repo, path, ref=ref)
                if text is None:
                    continue
                sources.append(
                    {
                        "workbench_repo": _optional_str(wb.get("repo")) or repo,
                        "workbench_full_name": _optional_str(wb.get("full_name")) or f"{owner}/{repo}",
                        "path": path,
                        "content": text,
                    }
                )
    return sources


def _walk_directory(
    client: ArtifactClientProtocol, owner: str, repo: str, root: str, ref: str | None
) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    stack = [root]
    seen: set[str] = set()
    while stack:
        path = stack.pop()
        if path in seen:
            continue
        seen.add(path)
        entries = client.list_repo_directory(owner, repo, path, ref=ref)
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            kind = _optional_str(entry.get("type"))
            entry_path = _optional_str(entry.get("path"))
            if not entry_path:
                continue
            if kind == "dir":
                stack.append(_ensure_trailing_slash(entry_path))
            elif kind == "file":
                files.append(entry)
    return files


def _parse_artifacts(
    sources: list[dict[str, Any]], workbenches: list[dict[str, Any]], now_dt: datetime, findings: list[dict[str, Any]]
) -> list[Artifact]:
    wb_full_names = {
        _optional_str(wb.get("repo")): _optional_str(wb.get("full_name")) for wb in workbenches if _optional_str(wb.get("repo"))
    }
    artifacts: list[Artifact] = []
    for source in sources:
        path = _optional_str(source.get("path"))
        if not path:
            continue
        workbench_repo = _optional_str(source.get("workbench_repo")) or _workbench_from_source(source, workbenches)
        if not workbench_repo:
            continue
        workbench_full_name = _optional_str(source.get("workbench_full_name")) or wb_full_names.get(workbench_repo)
        root_type = _artifact_type(path)
        content = _optional_str(source.get("content")) or ""
        metadata = _parse_metadata(content)
        explicit_type = _optional_str(metadata.get("artifact_type") or metadata.get("type"))
        artifact_type = _canonical_artifact_type(explicit_type) or root_type or "unknown"
        unknown_shape = _is_unknown_shape(path, root_type, metadata)
        if unknown_shape:
            artifact_type = "unknown"
            _append_finding(
                findings,
                "warning",
                "unknown_artifact_shape",
                workbench_repo,
                path,
                "File under a recognized artifact path did not match a known artifact metadata shape.",
                {"path": path, "recognized_root": root_type is not None},
            )
        artifact_id = _optional_str(metadata.get("id") or metadata.get("artifact_id"))
        title = _optional_str(metadata.get("title")) or _heading_title(content)
        raw_status = _optional_str(metadata.get("status"))
        status = _normalize_status(raw_status)
        target_repos = _parse_string_list(metadata.get("target_repos") or metadata.get("target_repo"))
        precision_mode = _optional_str(metadata.get("precision_mode"))
        grilled = metadata.get("grilled") if "grilled" in metadata else metadata.get("grill")
        created_at = _optional_str(metadata.get("created") or metadata.get("created_at") or metadata.get("date"))
        created_dt = _parse_datetime(created_at)
        related_prd = _optional_str(
            metadata.get("prd") or metadata.get("prd_id") or metadata.get("related_prd") or metadata.get("source_prd")
        )
        epic_id = _optional_str(metadata.get("epic") or metadata.get("epic_id"))
        age_days = _age_days(created_dt, now_dt)
        artifact = Artifact(
            workbench_repo=workbench_repo,
            workbench_full_name=workbench_full_name,
            path=path,
            artifact_type=artifact_type,
            raw_artifact_type=root_type,
            metadata=metadata,
            artifact_id=artifact_id,
            title=title,
            status=status,
            target_repos=target_repos,
            precision_mode=precision_mode,
            grilled=grilled,
            grill_resolved=_grill_resolved(grilled),
            created_at=created_at,
            created_dt=created_dt,
            age_days=age_days,
            related_prd=related_prd,
            epic_id=epic_id,
        )
        artifacts.append(artifact)
    return artifacts


def _is_unknown_shape(path: str, root_type: str | None, metadata: dict[str, Any]) -> bool:
    if root_type is None:
        return True
    suffix = path.lower().rsplit("/", 1)[-1]
    if not (suffix.endswith(".md") or suffix.endswith(".mdx")):
        return True
    if not metadata:
        return True
    if not (metadata.get("id") or metadata.get("artifact_id") or metadata.get("status")):
        return True
    return False


def _ledgers_by_workbench(workbenches: list[dict[str, Any]]) -> dict[str, dict[str, list[LedgerEntry]]]:
    ledgers: dict[str, dict[str, list[LedgerEntry]]] = {}
    for wb in workbenches:
        repo = _optional_str(wb.get("repo"))
        if not repo:
            continue
        ledgers[repo] = {
            "approved": _ledger_entries(wb.get("approved"), "approved"),
            "published": _ledger_entries(wb.get("published"), "published"),
            "rejected": _ledger_entries(wb.get("rejected"), "rejected"),
        }
    return ledgers


def _ledger_entries(data: Any, stage: str) -> list[LedgerEntry]:
    entries: list[LedgerEntry] = []
    for raw in _iter_ledger_raw_entries(data):
        if not isinstance(raw, dict):
            continue
        path = _optional_str(raw.get("path") or raw.get("artifact_path") or raw.get("file") or raw.get("file_path"))
        artifact_id = _optional_str(raw.get("id") or raw.get("artifact_id") or raw.get("prd_id"))
        reason = _optional_str(raw.get("reason") or raw.get("rejection_reason") or raw.get("message"))
        entry_stage = _normalize_status(_optional_str(raw.get("status") or raw.get("stage")) or stage)
        entries.append(LedgerEntry(stage=entry_stage if entry_stage != "unknown" else stage, path=path, artifact_id=artifact_id, reason=reason, raw=dict(raw)))
    return entries


def _iter_ledger_raw_entries(data: Any) -> Iterable[dict[str, Any]]:
    if data is None:
        return []
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if not isinstance(data, dict):
        return []
    for key in ("entries", "artifacts", "items", "records", "approved", "published", "rejected"):
        value = data.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    mapped: list[dict[str, Any]] = []
    for key, value in data.items():
        if key in {"present", "parse_error", "value"}:
            continue
        if isinstance(value, dict):
            row = dict(value)
            if "/" in key and not any(field in row for field in ("path", "artifact_path", "file", "file_path")):
                row["path"] = key
            elif not any(field in row for field in ("id", "artifact_id", "prd_id")):
                row["id"] = key
            mapped.append(row)
    return mapped


def _reconcile_ledgers(
    artifacts: list[Artifact], ledgers_by_wb: dict[str, dict[str, list[LedgerEntry]]], findings: list[dict[str, Any]]
) -> None:
    by_wb_path: dict[tuple[str, str], Artifact] = {(artifact.workbench_repo, artifact.path): artifact for artifact in artifacts}
    by_wb_id: dict[tuple[str, str], Artifact] = {}
    for artifact in artifacts:
        if artifact.artifact_id:
            by_wb_id[(artifact.workbench_repo, artifact.artifact_id)] = artifact

    ledger_keys_by_stage: dict[tuple[str, str], set[tuple[str, str]]] = defaultdict(set)
    for wb_repo, ledgers in ledgers_by_wb.items():
        for stage, entries in ledgers.items():
            for entry in entries:
                artifact = None
                if entry.path:
                    ledger_keys_by_stage[(wb_repo, stage)].add(("path", entry.path))
                    artifact = by_wb_path.get((wb_repo, entry.path))
                if entry.artifact_id:
                    ledger_keys_by_stage[(wb_repo, stage)].add(("id", entry.artifact_id))
                    artifact = artifact or by_wb_id.get((wb_repo, entry.artifact_id))
                if artifact is None:
                    kind = "approved_ledger_missing_file" if stage == "approved" else f"{stage}_ledger_missing_file"
                    _append_finding(
                        findings,
                        "warning",
                        kind,
                        wb_repo,
                        entry.path,
                        f"{stage.title()} ledger references an artifact file that is absent from fetched artifact inventory.",
                        {"ledger_stage": stage, "path": entry.path, "id": entry.artifact_id},
                    )
                    continue
                artifact.ledger_statuses.add(stage)
                if artifact.status != "unknown" and artifact.status != stage:
                    _append_finding(
                        findings,
                        "warning",
                        "ledger_status_disagrees",
                        wb_repo,
                        artifact.path,
                        "Ledger stage and artifact metadata status disagree.",
                        {"ledger_stage": stage, "file_status": artifact.status, "path": artifact.path, "id": artifact.artifact_id},
                    )

    for artifact in artifacts:
        if artifact.status not in {"approved", "published", "rejected"}:
            continue
        stage_keys = ledger_keys_by_stage[(artifact.workbench_repo, artifact.status)]
        in_ledger = ("path", artifact.path) in stage_keys or bool(artifact.artifact_id and ("id", artifact.artifact_id) in stage_keys)
        if not in_ledger:
            _append_finding(
                findings,
                "warning",
                "file_status_not_in_ledger",
                artifact.workbench_repo,
                artifact.path,
                "Artifact metadata status is terminal or published but matching lifecycle ledger entry is missing.",
                {"file_status": artifact.status, "path": artifact.path, "id": artifact.artifact_id},
            )


def _evaluate_artifact_quality(
    artifacts: list[Artifact],
    registered_by_wb: dict[str, list[dict[str, Any]]],
    config: EffectiveConfig,
    now_dt: datetime,
    findings: list[dict[str, Any]],
) -> None:
    for artifact in artifacts:
        if artifact.artifact_type == "unknown":
            artifact.findings.append("unknown_artifact_shape")
            continue
        if not artifact.artifact_id:
            _artifact_finding(findings, artifact, "warning", "missing_artifact_id", "Artifact metadata is missing required id.", {})
        if artifact.status == "unknown":
            _artifact_finding(findings, artifact, "warning", "missing_status", "Artifact metadata is missing required status.", {})
        if artifact.artifact_type in DRAFT_PRODUCING_TYPES:
            if not artifact.target_repos:
                _artifact_finding(findings, artifact, "warning", "missing_target_repos", "Artifact metadata is missing target_repos.", {})
            if not artifact.grill_resolved:
                _artifact_finding(findings, artifact, "warning", "missing_grill_receipt", "Draft-producing artifact lacks resolved grilled metadata.", {})
            if not artifact.precision_mode:
                _artifact_finding(findings, artifact, "warning", "precision_mode_missing", "Draft-producing artifact lacks precision_mode metadata.", {})
        known_targets = _known_targets(registered_by_wb.get(artifact.workbench_repo, []), artifact.workbench_full_name)
        for target in artifact.target_repos:
            if _normalize_target(target) not in known_targets:
                _artifact_finding(
                    findings,
                    artifact,
                    "warning",
                    "target_repo_unknown",
                    "Artifact targets a repository not listed in parsed project.conf registered repos.",
                    {"target_repo": target, "known_targets": sorted(known_targets)},
                )
        if artifact.status == "draft" and artifact.age_days is not None and artifact.age_days > config.stale_draft_days:
            artifact.stale = True
            _artifact_finding(
                findings,
                artifact,
                "warning",
                "stale_draft",
                "Draft artifact is older than the configured stale draft threshold.",
                {"age_days": artifact.age_days, "threshold_days": config.stale_draft_days, "now": _isoformat_z(now_dt)},
            )
        if artifact.status == "published" and artifact.age_days is not None and artifact.age_days > config.published_waiting_days:
            artifact.stale = True
            _artifact_finding(
                findings,
                artifact,
                "warning",
                "stale_published_waiting_approval",
                "Published artifact has waited longer than the configured approval threshold.",
                {"age_days": artifact.age_days, "threshold_days": config.published_waiting_days, "now": _isoformat_z(now_dt)},
            )


def _artifact_finding(
    findings: list[dict[str, Any]], artifact: Artifact, severity: str, kind: str, message: str, evidence: dict[str, Any]
) -> None:
    artifact.findings.append(kind)
    payload = {"path": artifact.path, "id": artifact.artifact_id, **evidence}
    _append_finding(findings, severity, kind, artifact.workbench_repo, artifact.path, message, payload)


def _prd_and_epic_evidence(
    prds: list[Artifact], artifacts: list[Artifact], prs: list[dict[str, Any]], findings: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    downstream_by_prd: dict[tuple[str, str], list[Artifact]] = defaultdict(list)
    for artifact in artifacts:
        if artifact.artifact_type == "prd" or not artifact.related_prd:
            continue
        downstream_by_prd[(artifact.workbench_repo, artifact.related_prd)].append(artifact)

    prd_coverage: list[dict[str, Any]] = []
    epic_evidence: list[dict[str, Any]] = []
    for prd in sorted(prds, key=lambda item: (item.workbench_repo, item.artifact_id or item.path)):
        related = downstream_by_prd.get((prd.workbench_repo, prd.artifact_id or ""), [])
        coverage = {name: _has_approved_type(related, name) for name in PLANNING_COVERAGE_TYPES}
        pr_matches = _matching_prs_for_targets(prs, prd.target_repos, prd.workbench_repo)
        ai_prs = [pr for pr in pr_matches if _optional_str(pr.get("classification")) in AI_PR_CLASSIFICATIONS]
        merged_ai_prs = [pr for pr in ai_prs if _optional_str(pr.get("state")) == "merged"]
        coverage["pr_evidence"] = bool(ai_prs)
        approved_planning = [artifact for artifact in related if artifact.status == "approved" and artifact.artifact_type in PLANNING_COVERAGE_TYPES]
        tier, evidence = _evidence_tier(prd, approved_planning, ai_prs, merged_ai_prs, coverage)
        pr_urls = [_optional_str(pr.get("url")) for pr in merged_ai_prs if _optional_str(pr.get("url"))]
        row = {
            "workbench_repo": prd.workbench_repo,
            "prd_id": prd.artifact_id,
            "prd_path": prd.path,
            "status": prd.status,
            "target_repos": list(prd.target_repos),
            "coverage": coverage,
            "approved_planning_artifact_count": len(approved_planning),
            "pr_urls": pr_urls,
            "tier": tier,
            "data_quality": _row_data_quality([finding for finding in findings if finding.get("artifact_path") == prd.path]),
        }
        prd_coverage.append(row)
        epic_evidence.append(
            {
                "workbench_repo": prd.workbench_repo,
                "epic_id": prd.epic_id,
                "prd_id": prd.artifact_id,
                "prd_path": prd.path,
                "tier": tier,
                "meaning": _tier_meaning(tier),
                "target_repos": list(prd.target_repos),
                "evidence": evidence,
                "pr_urls": pr_urls,
                "data_quality": row["data_quality"],
            }
        )
    return prd_coverage, epic_evidence


def _evidence_tier(
    prd: Artifact,
    approved_planning: list[Artifact],
    ai_prs: list[dict[str, Any]],
    merged_ai_prs: list[dict[str, Any]],
    coverage: dict[str, bool],
) -> tuple[str, list[dict[str, Any]]]:
    evidence: list[dict[str, Any]] = []
    if prd.status == "approved":
        evidence.append({"type": "approved_prd", "path": prd.path, "id": prd.artifact_id})
    for artifact in approved_planning:
        evidence.append({"type": "approved_planning_artifact", "artifact_type": artifact.artifact_type, "path": artifact.path, "id": artifact.artifact_id})
    if coverage.get("ralph_plan"):
        evidence.append({"type": "ralph_plan", "present": True})
    for pr in ai_prs:
        evidence.append(
            {
                "type": "ai_pr",
                "url": _optional_str(pr.get("url")),
                "repo": _pr_repo_full_name(pr),
                "state": _optional_str(pr.get("state")),
                "classification": _optional_str(pr.get("classification")),
            }
        )
    if merged_ai_prs:
        return "tier_3_code_merged", evidence
    if ai_prs or coverage.get("ralph_plan"):
        return "tier_2_execution_started", evidence
    if prd.status == "approved" and approved_planning:
        return "tier_1_planning_complete", evidence
    return "tier_0_no_evidence", evidence


def _workbench_metrics(
    workbenches: list[dict[str, Any]],
    artifacts: list[Artifact],
    ledgers_by_wb: dict[str, dict[str, list[LedgerEntry]]],
    registered_by_wb: dict[str, list[dict[str, Any]]],
    findings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    artifacts_by_wb: dict[str, list[Artifact]] = defaultdict(list)
    for artifact in artifacts:
        artifacts_by_wb[artifact.workbench_repo].append(artifact)
    rows: list[dict[str, Any]] = []
    for wb in workbenches:
        repo = _optional_str(wb.get("repo"))
        if not repo:
            continue
        wb_artifacts = artifacts_by_wb.get(repo, [])
        findings_for_wb = [finding for finding in findings if finding.get("workbench_repo") == repo]
        prds = [artifact for artifact in wb_artifacts if artifact.artifact_type == "prd"]
        counts_by_type = Counter(artifact.artifact_type for artifact in wb_artifacts)
        counts_by_status = Counter(artifact.status for artifact in wb_artifacts)
        funnel = {status: sum(1 for artifact in prds if artifact.status == status) for status in FUNNEL_STATUSES}
        funnel["total"] = len(prds)
        target_artifacts = [artifact for artifact in wb_artifacts if artifact.artifact_type in DRAFT_PRODUCING_TYPES]
        known_targets = _known_targets(registered_by_wb.get(repo, []), _optional_str(wb.get("full_name")))
        unknown_target_count = sum(
            1 for artifact in target_artifacts for target in artifact.target_repos if _normalize_target(target) not in known_targets
        )
        with_known_targets = sum(1 for artifact in target_artifacts if artifact.target_repos)
        grill_required = [artifact for artifact in wb_artifacts if artifact.artifact_type in DRAFT_PRODUCING_TYPES]
        precision_required = grill_required
        ledgers = ledgers_by_wb.get(repo, {})
        rejected_entries = ledgers.get("rejected", [])
        row = {
            "workbench_repo": repo,
            "workbench_full_name": _optional_str(wb.get("full_name")),
            "label": _optional_str(wb.get("label")),
            "artifact_count": len(wb_artifacts),
            "artifact_counts_by_type": dict(sorted(counts_by_type.items())),
            "artifact_counts_by_status": {status: counts_by_status.get(status, 0) for status in STATUSES},
            "prd_funnel": funnel,
            "median_age_days_by_stage": _median_age_by_stage(wb_artifacts),
            "stale_draft_count": sum(1 for artifact in wb_artifacts if artifact.status == "draft" and artifact.stale),
            "stale_published_count": sum(1 for artifact in wb_artifacts if artifact.status == "published" and artifact.stale),
            "published_waiting_approval_count": sum(1 for artifact in wb_artifacts if artifact.status == "published"),
            "rejection_count": len(rejected_entries),
            "rejection_reasons": [entry.reason for entry in rejected_entries if entry.reason],
            "grill_receipt_coverage": _coverage_bucket(len(grill_required), sum(1 for artifact in grill_required if artifact.grill_resolved)),
            "precision_mode_coverage": _coverage_bucket(len(precision_required), sum(1 for artifact in precision_required if artifact.precision_mode)),
            "target_repo_coverage": {
                "artifact_count": len(target_artifacts),
                "with_target_repos": with_known_targets,
                "unknown_target_count": unknown_target_count,
                "ratio": _ratio(with_known_targets, len(target_artifacts)),
            },
            "graphify_coverage": _graphify_coverage(registered_by_wb.get(repo, [])),
            "data_quality": _row_data_quality(findings_for_wb),
        }
        rows.append(row)
    return rows


def _artifact_metric(artifact: Artifact) -> dict[str, Any]:
    return {
        "workbench_repo": artifact.workbench_repo,
        "workbench_full_name": artifact.workbench_full_name,
        "path": artifact.path,
        "artifact_type": artifact.artifact_type,
        "id": _safe_output_text(artifact.artifact_id),
        "title": _safe_output_text(artifact.title),
        "status": artifact.status,
        "created_at": artifact.created_at,
        "age_days": artifact.age_days,
        "target_repos": [_safe_output_text(target) for target in artifact.target_repos],
        "precision_mode": _safe_output_text(artifact.precision_mode),
        "grilled": _safe_metadata_value(artifact.grilled),
        "grill_resolved": artifact.grill_resolved,
        "related_prd": _safe_output_text(artifact.related_prd),
        "epic_id": _safe_output_text(artifact.epic_id),
        "ledger_statuses": sorted(artifact.ledger_statuses),
        "stale": artifact.stale,
        "metadata_quality": {"status": "clean" if not artifact.findings else "warnings", "findings": sorted(set(artifact.findings))},
        "data_quality": {"status": "clean" if not artifact.findings else "warnings", "finding_count": len(set(artifact.findings))},
    }


def _template_health(
    config: EffectiveConfig,
    workbenches: list[dict[str, Any]],
    registered_by_wb: dict[str, list[dict[str, Any]]],
    now_dt: datetime,
    findings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    latest = config.latest_template_version
    for wb in workbenches:
        repo = _optional_str(wb.get("repo"))
        if not repo:
            continue
        record = wb.get("template_version_record") if isinstance(wb.get("template_version_record"), dict) else {}
        template_version = _optional_str(wb.get("template_version") or record.get("template_version") or record.get("version"))
        stamped_at = _optional_str(record.get("stamped_at") or record.get("upgraded_at") or record.get("updated_at") or record.get("created_at"))
        days_since = _age_days(_parse_datetime(stamped_at), now_dt)
        drift = _template_drift(template_version, latest)
        wb_findings = [finding for finding in findings if finding.get("workbench_repo") == repo and finding.get("type", "").startswith("template_")]
        rows.append(
            {
                "workbench_repo": repo,
                "template_version": template_version,
                "latest_template_version": latest,
                "drift_status": drift,
                "days_since_stamped_or_upgraded": days_since,
                "graphify_coverage": _graphify_coverage(registered_by_wb.get(repo, [])),
                "precision_mode": _optional_str(wb.get("precision_mode")),
                "graphify_mode": _optional_str(wb.get("graphify_mode")),
                "data_quality": _row_data_quality(wb_findings),
            }
        )
    return rows


def _summary(
    workbenches: list[dict[str, Any]],
    artifacts: list[Artifact],
    prds: list[Artifact],
    findings: list[dict[str, Any]],
    epic_evidence: list[dict[str, Any]],
    template_health: list[dict[str, Any]],
    data_quality: dict[str, Any],
    artifact_source_mode: str,
) -> dict[str, Any]:
    tier_counts = Counter(row["tier"] for row in epic_evidence)
    drift_counts = Counter(row["drift_status"] for row in template_health)
    return {
        "workbench_count": len(workbenches),
        "verified_workbench_count": sum(1 for wb in workbenches if wb.get("classification") == "verified_workbench"),
        "artifact_count": len(artifacts),
        "prd_count": len(prds),
        "finding_count": len(findings),
        "stale_draft_count": sum(1 for artifact in artifacts if artifact.status == "draft" and artifact.stale),
        "published_waiting_approval_count": sum(1 for artifact in artifacts if artifact.status == "published"),
        "data_quality_status": data_quality["status"],
        "artifact_source": artifact_source_mode,
        "epic_evidence_counts": dict(sorted(tier_counts.items())),
        "template_drift_counts": dict(sorted(drift_counts.items())),
    }


def _append_finding(
    findings: list[dict[str, Any]],
    severity: str,
    kind: str,
    workbench_repo: str | None,
    artifact_path: str | None,
    message: str,
    evidence: dict[str, Any],
) -> None:
    finding = {
        "severity": severity,
        "type": kind,
        "workbench_repo": workbench_repo,
        "artifact_path": artifact_path,
        "message": message,
        "evidence": _redact_data(evidence),
    }
    findings.append(finding)


def _data_quality(findings: list[dict[str, Any]]) -> dict[str, Any]:
    by_type = Counter(_optional_str(finding.get("type")) or "unknown" for finding in findings)
    by_severity = Counter(_optional_str(finding.get("severity")) or "unknown" for finding in findings)
    if by_severity.get("error", 0):
        status = "error"
    elif findings:
        status = "warnings"
    else:
        status = "clean"
    badges = ["clean"] if status == "clean" else [f"{severity}:{count}" for severity, count in sorted(by_severity.items())]
    return {
        "status": status,
        "finding_count": len(findings),
        "counts_by_type": dict(sorted(by_type.items())),
        "counts_by_severity": dict(sorted(by_severity.items())),
        "badges": badges,
    }


def _row_data_quality(findings: list[dict[str, Any]]) -> dict[str, Any]:
    quality = _data_quality(findings)
    return {"status": quality["status"], "finding_count": quality["finding_count"], "badges": quality["badges"]}


def _registered_repos_by_workbench(inventory: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for repo in inventory.get("registered_repos", []):
        if not isinstance(repo, dict):
            continue
        workbench_repo = _optional_str(repo.get("workbench_repo"))
        if workbench_repo:
            result[workbench_repo].append(repo)
    return result


def _known_targets(registered_repos: list[dict[str, Any]], workbench_full_name: str | None = None) -> set[str]:
    targets: set[str] = set()
    if workbench_full_name:
        targets.add(_normalize_target(workbench_full_name))
        targets.add(_normalize_target(workbench_full_name.split("/", 1)[-1]))
    for repo in registered_repos:
        for value in (repo.get("name"), repo.get("full_name"), repo.get("url")):
            name = _target_name(value)
            if name:
                targets.add(_normalize_target(name))
                if "/" in name:
                    targets.add(_normalize_target(name.split("/", 1)[-1]))
    return targets


def _target_name(value: Any) -> str | None:
    text = _optional_str(value)
    if not text:
        return None
    if ":" in text and "://" not in text and "@" in text:
        path = text.split(":", 1)[1]
        return path[:-4] if path.endswith(".git") else path
    parsed = urlparse(text)
    if parsed.scheme and parsed.netloc:
        path = parsed.path.strip("/")
        if path.endswith(".git"):
            path = path[:-4]
        return path or None
    return text


def _matching_prs_for_targets(prs: list[dict[str, Any]], targets: list[str], workbench_repo: str) -> list[dict[str, Any]]:
    if not targets:
        return []
    normalized_targets = {_normalize_target(target) for target in targets}
    matches: list[dict[str, Any]] = []
    for pr in prs:
        repo = pr.get("repo") if isinstance(pr.get("repo"), dict) else {}
        repo_names = {
            _normalize_target(repo.get("name")),
            _normalize_target(repo.get("full_name")),
            _normalize_target((_optional_str(repo.get("full_name")) or "/").split("/", 1)[-1]),
        }
        if normalized_targets & repo_names:
            matches.append(pr)
            continue
        workbench_repos = repo.get("workbench_repos") if isinstance(repo.get("workbench_repos"), list) else []
        if workbench_repo in workbench_repos and normalized_targets & repo_names:
            matches.append(pr)
    return matches


def _has_approved_type(artifacts: list[Artifact], artifact_type: str) -> bool:
    if artifact_type == "ralph_plan":
        return any(_is_ralph_plan(artifact) for artifact in artifacts)
    return any(artifact.artifact_type == artifact_type and artifact.status == "approved" for artifact in artifacts)


def _is_ralph_plan(artifact: Artifact) -> bool:
    explicit = _optional_str(artifact.metadata.get("artifact_type") or artifact.metadata.get("type"))
    return (
        _canonical_artifact_type(explicit) == "ralph_plan"
        or "ralph" in artifact.path.lower()
        or bool(artifact.metadata.get("ralph_plan") or artifact.metadata.get("ralph"))
    )


def _tier_meaning(tier: str) -> str:
    return {
        "tier_0_no_evidence": "Epic or PRD exists but no approved downstream evidence.",
        "tier_1_planning_complete": "PRD and downstream planning artifacts are approved.",
        "tier_2_execution_started": "Ralph plan or AI PR evidence exists for target repos.",
        "tier_3_code_merged": "Linked or inferred AI PRs are merged for target repos.",
        "tier_4_jira_confirmed": "Reserved for future Jira integration, not used in MVP.",
    }.get(tier, "Unknown evidence tier.")


def _median_age_by_stage(artifacts: list[Artifact]) -> dict[str, int | None]:
    result: dict[str, int | None] = {}
    for status in FUNNEL_STATUSES:
        ages = [artifact.age_days for artifact in artifacts if artifact.status == status and artifact.age_days is not None]
        result[status] = int(median(ages)) if ages else None
    return result


def _coverage_bucket(total: int, covered: int) -> dict[str, Any]:
    return {"required_count": total, "covered_count": covered, "ratio": _ratio(covered, total)}


def _graphify_coverage(registered_repos: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(registered_repos)
    graphified = sum(1 for repo in registered_repos if repo.get("graphified") is True)
    return {"registered_repo_count": total, "graphified_count": graphified, "ratio": _ratio(graphified, total)}


def _template_drift(current: str | None, latest: str | None) -> str:
    if not current or not latest:
        return "unknown"
    if current == latest:
        return "current"
    compared = _compare_versions(current, latest)
    if compared is not None:
        return "behind" if compared < 0 else "current"
    return "behind" if current < latest else "current"


def _compare_versions(left: str, right: str) -> int | None:
    left_parts = _version_parts(left)
    right_parts = _version_parts(right)
    if not left_parts or not right_parts:
        return None
    max_len = max(len(left_parts), len(right_parts))
    left_parts.extend([0] * (max_len - len(left_parts)))
    right_parts.extend([0] * (max_len - len(right_parts)))
    if left_parts < right_parts:
        return -1
    if left_parts > right_parts:
        return 1
    return 0


def _version_parts(value: str) -> list[int]:
    return [int(part) for part in re.findall(r"\d+", value)]


def _parse_metadata(content: str) -> dict[str, Any]:
    frontmatter = _frontmatter_block(content)
    if frontmatter is not None:
        return _parse_key_values(frontmatter)
    return _parse_header_metadata(content)


def _frontmatter_block(content: str) -> str | None:
    lines = content.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    body: list[str] = []
    for line in lines[1:]:
        if line.strip() == "---":
            return "\n".join(body)
        body.append(line)
    return None


def _parse_header_metadata(content: str) -> dict[str, Any]:
    header_lines: list[str] = []
    for line in content.splitlines()[:80]:
        stripped = line.strip().lstrip("#").strip()
        if not stripped:
            if header_lines:
                break
            continue
        if re.match(r"^[A-Za-z_][A-Za-z0-9_-]*\s*:", stripped):
            header_lines.append(stripped)
            continue
        if header_lines:
            break
    return _parse_key_values("\n".join(header_lines)) if header_lines else {}


def _parse_key_values(text: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    current_key: str | None = None
    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        list_match = re.match(r"^\s*-\s+(.+)$", raw_line)
        if list_match and current_key:
            existing = result.setdefault(current_key, [])
            if isinstance(existing, list):
                existing.append(_parse_scalar(list_match.group(1).strip()))
            continue
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.*)$", raw_line.strip())
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        normalized_key = key.replace("-", "_")
        if value == "":
            result[normalized_key] = []
            current_key = normalized_key
        else:
            result[normalized_key] = _parse_scalar(value)
            current_key = normalized_key
    return result


def _parse_scalar(value: str) -> Any:
    stripped = value.strip()
    if not stripped:
        return ""
    if stripped.startswith("[") and stripped.endswith("]"):
        inner = stripped[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part.strip()) for part in inner.split(",") if part.strip()]
    if (stripped.startswith('"') and stripped.endswith('"')) or (stripped.startswith("'") and stripped.endswith("'")):
        return stripped[1:-1]
    lowered = stripped.lower()
    if lowered in {"true", "yes", "on"}:
        return True
    if lowered in {"false", "no", "off"}:
        return False
    if lowered in {"null", "none"}:
        return None
    return stripped


def _heading_title(content: str) -> str | None:
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip() or None
    return None


def _artifact_type(path: str) -> str | None:
    for root, artifact_type in ARTIFACT_TYPE_BY_ROOT.items():
        if path.startswith(root):
            return artifact_type
    return None


def _canonical_artifact_type(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "engineering_spec": "eng_spec",
        "eng": "eng_spec",
        "spec": "eng_spec",
        "test_plan": "test_plan",
        "test_cases": "test_cases",
        "test_spec": "test_spec",
        "ralph": "ralph_plan",
        "ralph_plan": "ralph_plan",
        "prd": "prd",
        "epic": "epic",
        "design": "design",
        "tdd": "tdd",
        "bdd": "bdd",
        "adr": "adr",
        "erd": "erd",
    }
    return aliases.get(normalized, normalized)


def _normalize_status(value: str | None) -> str:
    if not value:
        return "unknown"
    normalized = value.strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {"approved": "approved", "publish": "published", "published": "published", "draft": "draft", "rejected": "rejected"}
    return aliases.get(normalized, normalized if normalized in STATUSES else "unknown")


def _parse_string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, bool):
        return []
    if isinstance(value, list):
        return [_optional_str(item).strip() for item in value if _optional_str(item) and _optional_str(item).strip()]
    text = _optional_str(value)
    if not text:
        return []
    stripped = text.strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        return _parse_string_list(_parse_scalar(stripped))
    if "," in stripped:
        return [part.strip() for part in stripped.split(",") if part.strip()]
    return [stripped]


def _grill_resolved(value: Any) -> bool:
    if value is True:
        return True
    if value is False or value is None:
        return False
    text = _optional_str(value)
    if not text:
        return False
    return text.strip().lower() not in {"false", "no", "off", "none", "null", "todo", "tbd", "unresolved", "missing"}


def _safe_metadata_value(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return _safe_output_text(value) if isinstance(value, str) else value
    if isinstance(value, list):
        return [_safe_metadata_value(item) for item in value]
    return _safe_output_text(str(value))


def _safe_output_text(value: str | None) -> str | None:
    if value is None:
        return None
    redacted = value
    for pattern in _TOKEN_PATTERNS:
        redacted = pattern.sub(lambda match: f"{match.group(1)}=[REDACTED]" if match.lastindex else "[REDACTED]", redacted)
    return redacted


def _redact_data(value: Any) -> Any:
    if isinstance(value, str):
        return _safe_output_text(value)
    if isinstance(value, list):
        return [_redact_data(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _redact_data(item) for key, item in value.items()}
    return value


def _workbench_from_source(source: dict[str, Any], workbenches: list[dict[str, Any]]) -> str | None:
    full_name = _optional_str(source.get("workbench_full_name") or source.get("repo") or source.get("workbench"))
    if full_name:
        repo = full_name.split("/", 1)[-1]
        return repo
    if len(workbenches) == 1:
        return _optional_str(workbenches[0].get("repo"))
    return None


def _owner_repo(row: dict[str, Any], org: str) -> tuple[str, str]:
    full_name = _optional_str(row.get("full_name"))
    if full_name and "/" in full_name:
        owner, repo = full_name.split("/", 1)
        return owner, repo
    return org, _optional_str(row.get("repo") or row.get("name")) or ""


def _pr_repo_full_name(pr: dict[str, Any]) -> str | None:
    repo = pr.get("repo") if isinstance(pr.get("repo"), dict) else {}
    return _optional_str(repo.get("full_name") or repo.get("name"))


def _normalize_target(value: Any) -> str:
    text = _target_name(value) or ""
    return text.strip().lower().removesuffix(".git")


def _parse_json_object(text: str | None) -> dict[str, Any]:
    if text is None:
        return {"entries": []}
    try:
        data = json.loads(text or "{}")
    except json.JSONDecodeError:
        return {"present": True, "parse_error": True, "entries": []}
    if isinstance(data, dict):
        return data
    if isinstance(data, list):
        return {"entries": data}
    return {"value": data, "entries": []}


def _coerce_datetime(value: str | datetime | None) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    return _parse_datetime(value)


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    raw = value.strip()
    if not raw:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}$", raw):
        raw = f"{raw}T00:00:00Z"
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _age_days(created: datetime | None, now_dt: datetime) -> int | None:
    if created is None:
        return None
    delta = now_dt.astimezone(UTC) - created.astimezone(UTC)
    return max(0, int(delta.total_seconds() // 86400))


def _isoformat_z(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _ratio(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return round(numerator / denominator, 4)


def _ensure_trailing_slash(value: str) -> str:
    return value if value.endswith("/") else f"{value}/"


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return str(value)
