import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workbench_lens.cli import main
from workbench_lens.config import load_config
from workbench_lens.dashboard import build_dashboard_bundle, create_dashboard_data, scan_paths_for_secrets


ORG = "Invenco-Cloud-Systems-ICS"
FETCHED = "2026-06-05T00:00:00Z"
NOW = "2026-06-05T12:00:00Z"
STALE_NOW = "2026-06-07T00:00:00Z"
PRIVATE_AUTHOR = "alice-private"
SECRET_VALUE = "ghp_" + ("A" * 36)


SECTION_IDS = [
    "action-required",
    "overview",
    "lifecycle-funnel",
    "workbenches",
    "ai-prs",
    "artifacts-epics",
    "template-health",
    "data-quality",
    "adoption-highlights",
]


def cfg(output_dir: Path, extra=None):
    return load_config(
        argv=[
            "--dashboard-output",
            str(output_dir),
            "--default-window-days",
            "90",
            "--stale-scan-hours",
            "24",
            "--latest-template-version",
            "2026.06.05",
            *(extra or []),
        ],
        env={},
        config_path=None,
    )


def inventory_fixture():
    return {
        "org": ORG,
        "fetched_at": FETCHED,
        "summary": {"workbench_count": 2, "active_workbench_count": 2, "registered_repo_count": 2},
        "workbenches": [
            {
                "repo": "wb-payments",
                "full_name": f"{ORG}/wb-payments",
                "url": f"https://github.example/{ORG}/wb-payments",
                "owner": {"login": "team-payments", "type": "Team"},
                "classification": "verified_workbench",
                "label": "Payments Workbench",
                "prefix_matches": ["wb-"],
                "topic_match": True,
                "topics": ["ai-workbench"],
                "template_version": "2026.06.01",
                "template_version_record": {"template_version": "2026.06.01", "stamped_at": "2026-06-01T00:00:00Z"},
                "identity_files": {"project.conf": True, ".workbench-manifest.json": True},
                "registered_repo_count": 2,
                "archived": False,
                "raw_snapshots": {"debug": SECRET_VALUE},
            },
            {
                "repo": "wb-ops",
                "full_name": f"{ORG}/wb-ops",
                "url": f"https://github.example/{ORG}/wb-ops",
                "owner": {"login": "team-ops", "type": "Team"},
                "classification": "probable_workbench",
                "label": "Ops Workbench",
                "prefix_matches": ["wb-"],
                "topic_match": False,
                "topics": [],
                "template_version": None,
                "identity_files": {"project.conf": False, ".workbench-manifest.json": True},
                "registered_repo_count": 0,
                "archived": False,
            },
        ],
        "registered_repos": [
            {
                "name": "payments-api",
                "full_name": f"{ORG}/payments-api",
                "url": f"https://github.example/{ORG}/payments-api",
                "role": "primary",
                "graphified": True,
                "workbench_repo": "wb-payments",
                "workbench_full_name": f"{ORG}/wb-payments",
            },
            {
                "name": "payments-ui",
                "full_name": f"{ORG}/payments-ui",
                "url": f"https://github.example/{ORG}/payments-ui",
                "role": "supporting",
                "graphified": False,
                "workbench_repo": "wb-payments",
                "workbench_full_name": f"{ORG}/wb-payments",
            },
        ],
        "findings": [
            {
                "severity": "error",
                "workbench_repo": "wb-ops",
                "type": "project_conf_parse_failed",
                "message": "project.conf could not be parsed safely; repository scan continued.",
                "evidence": {"path": "project.conf"},
            },
            {
                "severity": "warning",
                "workbench_repo": "wb-payments",
                "type": "registered_repo_inaccessible",
                "message": "Registered repo was inaccessible during PR scan.",
                "evidence": {"repo": "payments-ui"},
            },
        ],
        "api_usage": {"requests": 99},
    }


def pr_fixture():
    return {
        "org": ORG,
        "fetched_at": FETCHED,
        "inventory_fetched_at": FETCHED,
        "time_window": {"mode": "all", "rule": "all fetched PRs are included"},
        "summary": {"pr_count": 3},
        "pull_requests": [
            {
                "id": f"{ORG}/payments-api#10",
                "number": 10,
                "title": "Codex payment routing update " + SECRET_VALUE,
                "url": f"https://github.example/{ORG}/payments-api/pull/10",
                "repo": {"name": "payments-api", "full_name": f"{ORG}/payments-api", "workbench_repos": ["wb-payments"], "scope": "registered_code"},
                "state": "merged",
                "classification": "known_ai",
                "confidence": 96,
                "agent_family": "codex",
                "created_at": "2026-06-01T00:00:00Z",
                "updated_at": "2026-06-02T00:00:00Z",
                "merged_at": "2026-06-02T00:00:00Z",
                "author": {"login": PRIVATE_AUTHOR, "type": "User"},
                "body_excerpt": "body contains " + SECRET_VALUE,
                "reasons": [{"code": "body_marker", "field": "body", "score": 90, "message": "PR body contains configured AI marker."}],
            },
            {
                "id": f"{ORG}/payments-api#11",
                "number": 11,
                "title": "Potential Claude cleanup",
                "url": f"https://github.example/{ORG}/payments-api/pull/11",
                "repo": {"name": "payments-api", "full_name": f"{ORG}/payments-api", "workbench_repos": ["wb-payments"], "scope": "registered_code"},
                "state": "open",
                "classification": "suspected_ai",
                "confidence": 65,
                "created_at": "2025-01-01T00:00:00Z",
                "updated_at": "2025-01-02T00:00:00Z",
                "merged_at": None,
                "author": {"login": PRIVATE_AUTHOR, "type": "User"},
                "reasons": [{"code": "branch_marker", "field": "head_branch", "score": 65, "message": "Head branch matches configured AI pattern."}],
            },
            {
                "id": f"{ORG}/payments-api#12",
                "number": 12,
                "title": "Human hotfix",
                "url": f"https://github.example/{ORG}/payments-api/pull/12",
                "repo": {"name": "payments-api", "full_name": f"{ORG}/payments-api", "workbench_repos": ["wb-payments"], "scope": "registered_code"},
                "state": "closed",
                "classification": "human",
                "confidence": 80,
                "created_at": "2026-06-03T00:00:00Z",
                "updated_at": "2026-06-03T00:00:00Z",
                "author": {"login": PRIVATE_AUTHOR, "type": "User"},
                "reasons": [{"code": "human_author_no_marker", "message": "Human-looking author has no configured AI marker."}],
            },
        ],
        "findings": [
            {
                "severity": "warning",
                "type": "pr_attribution_ambiguous",
                "repo": f"{ORG}/payments-api",
                "message": "PR had weak but non-zero AI markers.",
                "evidence": {"number": 11},
            }
        ],
        "api_usage": {"requests": 12},
    }


def analytics_fixture():
    return {
        "org": ORG,
        "generated_at": FETCHED,
        "inventory_fetched_at": FETCHED,
        "prs_fetched_at": FETCHED,
        "summary": {
            "workbench_count": 2,
            "verified_workbench_count": 1,
            "artifact_count": 6,
            "prd_count": 5,
            "finding_count": 2,
            "epic_evidence_counts": {"tier_2_execution_started": 1, "tier_3_code_merged": 1},
            "template_drift_counts": {"behind": 1, "unknown": 1},
        },
        "workbench_metrics": [
            {
                "workbench_repo": "wb-payments",
                "workbench_full_name": f"{ORG}/wb-payments",
                "label": "Payments Workbench",
                "artifact_count": 6,
                "artifact_counts_by_type": {"prd": 5, "eng_spec": 1},
                "artifact_counts_by_status": {"draft": 2, "published": 1, "approved": 2, "rejected": 1, "unknown": 0},
                "prd_funnel": {"draft": 2, "published": 1, "approved": 1, "rejected": 1, "total": 5},
                "stale_draft_count": 1,
                "stale_published_count": 0,
                "published_waiting_approval_count": 1,
                "data_quality": {"status": "warnings", "finding_count": 2, "badges": ["warning:2"]},
            }
        ],
        "artifact_metrics": [
            {"workbench_repo": "wb-payments", "path": "product/outputs/prds/WBL-PRD-DRAFT.md", "artifact_type": "prd", "id": "WBL-PRD-DRAFT", "title": "Draft", "status": "draft", "created_at": "2026-06-01", "target_repos": ["payments-api"], "stale": False, "ledger_statuses": [], "data_quality": {"status": "clean", "finding_count": 0}},
            {"workbench_repo": "wb-payments", "path": "product/outputs/prds/WBL-PRD-PUBLISHED.md", "artifact_type": "prd", "id": "WBL-PRD-PUBLISHED", "title": "Published", "status": "published", "created_at": "2026-06-02", "target_repos": ["payments-api"], "stale": False, "ledger_statuses": ["published"], "data_quality": {"status": "clean", "finding_count": 0}},
            {"workbench_repo": "wb-payments", "path": "product/outputs/prds/WBL-PRD-APPROVED.md", "artifact_type": "prd", "id": "WBL-PRD-APPROVED", "title": "Approved " + SECRET_VALUE, "status": "approved", "created_at": "2026-06-03", "target_repos": ["payments-api"], "stale": False, "ledger_statuses": ["approved"], "data_quality": {"status": "warnings", "finding_count": 1}},
            {"workbench_repo": "wb-payments", "path": "product/outputs/prds/WBL-PRD-REJECTED.md", "artifact_type": "prd", "id": "WBL-PRD-REJECTED", "title": "Rejected", "status": "rejected", "created_at": "2026-06-04", "target_repos": ["payments-api"], "stale": False, "ledger_statuses": ["rejected"], "data_quality": {"status": "clean", "finding_count": 0}},
            {"workbench_repo": "wb-payments", "path": "product/outputs/prds/WBL-PRD-OLD.md", "artifact_type": "prd", "id": "WBL-PRD-OLD", "title": "Old draft", "status": "draft", "created_at": "2025-01-01", "target_repos": ["payments-api"], "stale": True, "ledger_statuses": [], "data_quality": {"status": "warnings", "finding_count": 1}},
            {"workbench_repo": "wb-payments", "path": "engineering/outputs/specs/WBL-ENG-APPROVED.md", "artifact_type": "eng_spec", "id": "WBL-ENG-APPROVED", "title": "Spec", "status": "approved", "created_at": "2026-06-03", "target_repos": ["payments-api"], "stale": False, "related_prd": "WBL-PRD-APPROVED", "data_quality": {"status": "clean", "finding_count": 0}},
        ],
        "prd_coverage": [
            {"workbench_repo": "wb-payments", "prd_id": "WBL-PRD-APPROVED", "prd_path": "product/outputs/prds/WBL-PRD-APPROVED.md", "status": "approved", "target_repos": ["payments-api"], "coverage": {"eng_spec": True, "pr_evidence": True}, "tier": "tier_3_code_merged"}
        ],
        "epic_evidence": [
            {"workbench_repo": "wb-payments", "epic_id": "EPIC-PAY", "prd_id": "WBL-PRD-APPROVED", "prd_path": "product/outputs/prds/WBL-PRD-APPROVED.md", "tier": "tier_3_code_merged", "meaning": "Linked or inferred AI PRs are merged.", "target_repos": ["payments-api"], "evidence": [{"type": "ai_pr", "url": f"https://github.example/{ORG}/payments-api/pull/10", "classification": "known_ai"}], "pr_urls": [f"https://github.example/{ORG}/payments-api/pull/10"], "data_quality": {"status": "clean", "finding_count": 0}},
            {"workbench_repo": "wb-payments", "epic_id": "EPIC-OLD", "prd_id": "WBL-PRD-OLD", "prd_path": "product/outputs/prds/WBL-PRD-OLD.md", "tier": "tier_2_execution_started", "meaning": "AI PR evidence exists.", "target_repos": ["payments-api"], "evidence": [{"type": "ai_pr", "url": f"https://github.example/{ORG}/payments-api/pull/11", "classification": "suspected_ai"}], "pr_urls": [f"https://github.example/{ORG}/payments-api/pull/11"], "data_quality": {"status": "warnings", "finding_count": 1}},
        ],
        "template_health": [
            {"workbench_repo": "wb-payments", "template_version": "2026.06.01", "latest_template_version": "2026.06.05", "drift_status": "behind", "days_since_stamped_or_upgraded": 4, "data_quality": {"status": "warnings", "finding_count": 1}},
            {"workbench_repo": "wb-ops", "template_version": None, "latest_template_version": "2026.06.05", "drift_status": "unknown", "days_since_stamped_or_upgraded": None, "data_quality": {"status": "warnings", "finding_count": 1}},
        ],
        "findings": [
            {"severity": "warning", "type": "ledger_status_disagrees", "workbench_repo": "wb-payments", "artifact_path": "product/outputs/prds/WBL-PRD-APPROVED.md", "message": "Ledger stage and artifact metadata status disagree.", "evidence": {"ledger_stage": "published", "file_status": "approved"}},
            {"severity": "warning", "type": "file_status_not_in_ledger", "workbench_repo": "wb-payments", "artifact_path": "product/outputs/prds/WBL-PRD-OLD.md", "message": "Artifact metadata status is terminal or published but matching lifecycle ledger entry is missing.", "evidence": {"path": "product/outputs/prds/WBL-PRD-OLD.md"}},
        ],
        "data_quality": {"status": "warnings", "finding_count": 2, "counts_by_type": {"ledger_status_disagrees": 1, "file_status_not_in_ledger": 1}, "badges": ["warning:2"]},
        "api_usage": {"requests": 4},
    }


def write_sources(tmp: Path):
    inv = tmp / "workbenches.json"
    prs = tmp / "prs.json"
    analytics = tmp / "analytics.json"
    inv.write_text(json.dumps(inventory_fixture()), encoding="utf-8")
    prs.write_text(json.dumps(pr_fixture()), encoding="utf-8")
    analytics.write_text(json.dumps(analytics_fixture()), encoding="utf-8")
    return inv, prs, analytics


class WblPrd004DashboardTests(unittest.TestCase):
    def test_build_cli_writes_static_bundle_and_does_not_instantiate_github_client(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            inv, prs, analytics = write_sources(tmp)
            out = tmp / "dashboard"

            with patch("workbench_lens.cli.GitHubRestClient", side_effect=AssertionError("live GitHub client forbidden for build")):
                exit_code = main([
                    "build",
                    "--inventory",
                    str(inv),
                    "--prs-output",
                    str(prs),
                    "--analytics-output",
                    str(analytics),
                    "--dashboard-output",
                    str(out),
                ])

            self.assertEqual(exit_code, 0)
            self.assertTrue((out / "index.html").exists())
            self.assertTrue((out / "assets" / "dashboard-data.json").exists())
            self.assertTrue((out / "assets" / "dashboard.js").exists())
            self.assertTrue((out / "assets" / "styles.css").exists())

            html = (out / "index.html").read_text(encoding="utf-8")
            script = (out / "assets" / "dashboard.js").read_text(encoding="utf-8")
            for section_id in SECTION_IDS:
                self.assertIn(f'id="{section_id}"', html)
            self.assertIn("Last fetched", html)
            self.assertNotIn("api.github.com", html + script)
            self.assertNotIn("fetch(", script)

    def test_overview_scorecards_stale_scan_warning_and_data_quality_badges_render(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            data = build_dashboard_bundle(cfg(Path(tmpdir)), inventory_fixture(), pr_fixture(), analytics_fixture(), now=STALE_NOW)

        warnings = {warning["type"] for warning in data["global_warnings"]}
        self.assertIn("scan_stale", warnings)
        scorecards = {card["key"]: card for card in data["windows"]["last_90_days"]["overview"]["scorecards"]}
        self.assertEqual(scorecards["verified_workbenches"]["value"], 1)
        self.assertEqual(scorecards["active_workbenches"]["value"], 2)
        self.assertEqual(scorecards["ai_prs_known"]["value"], 1)
        self.assertEqual(scorecards["ai_prs_known_plus_suspected"]["value"], 1)
        self.assertEqual(scorecards["artifacts_created"]["value"], 5)
        self.assertEqual(scorecards["approved_prds"]["value"], 1)
        self.assertEqual(scorecards["workbenches_behind_template_latest"]["value"], 1)
        self.assertGreaterEqual(scorecards["action_required_findings"]["value"], 1)
        self.assertIn("scan_stale", scorecards["action_required_findings"]["warnings"])
        self.assertEqual(data["last_fetched_at"], FETCHED)

    def test_ai_pr_view_keeps_known_and_suspected_separate_and_preserves_reasons(self):
        data = create_dashboard_data(cfg(Path("unused")), inventory_fixture(), pr_fixture(), analytics_fixture(), now=NOW)
        last_90 = data["windows"]["last_90_days"]["ai_prs"]
        all_time = data["windows"]["all_time"]["ai_prs"]

        self.assertEqual(last_90["known_count"], 1)
        self.assertEqual(last_90["suspected_count"], 0)
        self.assertEqual(all_time["known_count"], 1)
        self.assertEqual(all_time["suspected_count"], 1)
        self.assertEqual(last_90["known"][0]["classification"], "known_ai")
        self.assertEqual(last_90["known"][0]["reasons"][0]["code"], "body_marker")
        self.assertEqual(all_time["suspected"][0]["reasons"][0]["code"], "branch_marker")
        self.assertNotIn("author", last_90["known"][0])

    def test_lifecycle_funnel_counts_match_windowed_analytics_json(self):
        data = create_dashboard_data(cfg(Path("unused")), inventory_fixture(), pr_fixture(), analytics_fixture(), now=NOW)
        stages = {stage["key"]: stage["count"] for stage in data["windows"]["last_90_days"]["lifecycle_funnel"]["stages"]}

        self.assertEqual(stages["draft"], 1)
        self.assertEqual(stages["published"], 1)
        self.assertEqual(stages["approved"], 1)
        self.assertEqual(stages["rejected"], 1)
        self.assertEqual(stages["execution_started"], 1)
        self.assertEqual(stages["code_merged"], 1)

    def test_template_drift_and_ledger_drift_are_linked_to_detail_evidence(self):
        data = create_dashboard_data(cfg(Path("unused")), inventory_fixture(), pr_fixture(), analytics_fixture(), now=NOW)
        window = data["windows"]["last_90_days"]
        payments = next(row for row in window["workbenches"]["rows"] if row["repo"] == "wb-payments")

        self.assertEqual(payments["template"]["drift_status"], "behind")
        self.assertEqual(payments["detail"]["template_evidence"]["current"], "2026.06.01")
        self.assertIn("ledger_status_disagrees", payments["data_quality"]["finding_types"])
        action_types = {item["type"] for item in window["action_required"]["items"]}
        self.assertIn("ledger_status_disagrees", action_types)
        ledger_item = next(item for item in window["action_required"]["items"] if item["type"] == "ledger_status_disagrees")
        self.assertIn("Ledger stage", ledger_item["message"])
        self.assertEqual(ledger_item["evidence"].get("ledger_stage"), "published")

    def test_default_window_toggle_uses_precomputed_all_time_data_without_refetch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            data = build_dashboard_bundle(cfg(out), inventory_fixture(), pr_fixture(), analytics_fixture(), now=NOW)
            script = (out / "assets" / "dashboard.js").read_text(encoding="utf-8")
            html = (out / "index.html").read_text(encoding="utf-8")

        self.assertEqual(data["default_window"], "last_90_days")
        self.assertEqual(data["windows"]["last_90_days"]["ai_prs"]["suspected_count"], 0)
        self.assertEqual(data["windows"]["all_time"]["ai_prs"]["suspected_count"], 1)
        self.assertIn('value="all_time"', html)
        self.assertIn("dashboard-data", html)
        self.assertIn("change", script)
        self.assertNotIn("fetch(", script)

    def test_bundle_secret_scan_omits_tokens_raw_snapshots_and_individual_leaderboards(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            build_dashboard_bundle(cfg(out), inventory_fixture(), pr_fixture(), analytics_fixture(), now=NOW)
            combined = "\n".join(path.read_text(encoding="utf-8") for path in out.rglob("*") if path.is_file())
            scan = scan_paths_for_secrets([out])

        self.assertEqual(scan["findings"], [])
        self.assertNotIn(SECRET_VALUE, combined)
        self.assertNotIn("raw_snapshots", combined)
        self.assertNotIn("body_excerpt", combined)
        self.assertNotIn(PRIVATE_AUTHOR, combined)
        self.assertNotIn("leaderboard", combined.lower())
        self.assertNotIn("contributors", combined.lower())

    def test_accessibility_uses_native_controls_tables_and_textual_status_labels(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            build_dashboard_bundle(cfg(out), inventory_fixture(), pr_fixture(), analytics_fixture(), now=NOW)
            html = (out / "index.html").read_text(encoding="utf-8")
            script = (out / "assets" / "dashboard.js").read_text(encoding="utf-8")

        self.assertIn('aria-label="Dashboard time window"', html)
        self.assertIn("<table", html)
        self.assertIn("<details", script)
        self.assertIn("status-label", script)
        self.assertIn("Warning", script)


if __name__ == "__main__":
    unittest.main()
