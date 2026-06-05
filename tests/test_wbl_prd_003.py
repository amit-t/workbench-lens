import json
import unittest

from workbench_lens.config import load_config
from workbench_lens.analytics import ARTIFACT_ROOTS, scan_analytics


ORG = "Invenco-Cloud-Systems-ICS"
NOW = "2026-06-05T00:00:00Z"


def cfg(argv=None):
    return load_config(argv=["--org", ORG, *(argv or [])], env={}, config_path=None)


def artifact(path, frontmatter, body="artifact body must not leak"):
    metadata = "\n".join(f"{key}: {value}" for key, value in frontmatter.items())
    return {
        "workbench_repo": "wb-payments",
        "workbench_full_name": f"{ORG}/wb-payments",
        "path": path,
        "content": f"---\n{metadata}\n---\n# {frontmatter.get('title', frontmatter.get('id', 'Untitled'))}\n\n{body}\n",
    }


def inventory(*, artifacts=None, approved=None, published=None, rejected=None, workbenches=None, registered_repos=None):
    payload = {
        "org": ORG,
        "fetched_at": NOW,
        "summary": {"workbench_count": 1, "registered_repo_count": 2},
        "workbenches": workbenches
        or [
            {
                "repo": "wb-payments",
                "full_name": f"{ORG}/wb-payments",
                "url": f"https://github.example/{ORG}/wb-payments",
                "classification": "verified_workbench",
                "label": "Payments Workbench",
                "default_branch": "main",
                "template_version": "2026.06.01",
                "template_version_record": {"template_version": "2026.06.01", "stamped_at": "2026-06-01T00:00:00Z"},
                "graphify_mode": "auto",
                "precision_mode": "on",
                "registered_repo_count": 2,
                "approved": approved if approved is not None else {"entries": []},
                "published": published if published is not None else {"entries": []},
                "rejected": rejected if rejected is not None else {"entries": []},
            }
        ],
        "registered_repos": registered_repos
        or [
            {
                "name": "payments-api",
                "url": f"https://github.example/{ORG}/payments-api",
                "role": "primary",
                "graphified": True,
                "workbench_repo": "wb-payments",
                "workbench_full_name": f"{ORG}/wb-payments",
                "workbench_label": "Payments Workbench",
            },
            {
                "name": "payments-ui",
                "url": f"https://github.example/{ORG}/payments-ui",
                "role": "supporting",
                "graphified": False,
                "workbench_repo": "wb-payments",
                "workbench_full_name": f"{ORG}/wb-payments",
                "workbench_label": "Payments Workbench",
            },
        ],
        "findings": [],
    }
    if artifacts is not None:
        payload["artifact_files"] = list(artifacts)
    return payload


def prs(*pull_requests):
    return {"org": ORG, "fetched_at": NOW, "summary": {"pr_count": len(pull_requests)}, "pull_requests": list(pull_requests), "findings": []}


def known_ai_pr(number, *, state="merged", repo="payments-api", title="Implement WBL-PRD-ALPHA"):
    return {
        "id": f"{ORG}/{repo}#{number}",
        "number": number,
        "title": title,
        "url": f"https://github.example/{ORG}/{repo}/pull/{number}",
        "repo": {"name": repo, "full_name": f"{ORG}/{repo}", "workbench_repos": ["wb-payments"], "scope": "registered_code"},
        "head_branch": "codex/wbl-prd-alpha",
        "state": state,
        "classification": "known_ai",
        "confidence": 95,
        "created_at": "2026-06-01T00:00:00Z",
        "updated_at": "2026-06-02T00:00:00Z",
        "merged_at": "2026-06-02T00:00:00Z" if state == "merged" else None,
        "reasons": [{"code": "author_match"}],
    }


class FakeArtifactClient:
    def __init__(self, dirs, texts):
        self.dirs = dirs
        self.texts = texts
        self.directory_requests = []
        self.content_requests = []

    def list_repo_directory(self, org, repo, path, ref=None):
        self.directory_requests.append((org, repo, path, ref))
        return list(self.dirs.get((repo, path), []))

    def get_repo_text(self, org, repo, path, ref=None):
        self.content_requests.append((org, repo, path, ref))
        return self.texts.get((repo, path))


class WblPrd003AnalyticsTests(unittest.TestCase):
    def test_ledger_drift_findings_missing_file_file_not_in_ledger_and_disagreement(self):
        approved_path = "product/outputs/prds/WBL-PRD-APPROVED.md"
        published_path = "product/outputs/prds/WBL-PRD-PUBLISHED.md"
        missing_path = "product/outputs/prds/WBL-PRD-MISSING.md"
        artifacts = [
            artifact(
                approved_path,
                {
                    "id": "WBL-PRD-APPROVED",
                    "title": "Approved without ledger",
                    "status": "approved",
                    "target_repos": "[payments-api]",
                    "precision_mode": "on",
                    "grilled": "docs/grills/approved.md",
                    "created": "2026-06-01",
                    "epic": "epic-payments",
                },
                body="secret token=ghp_abcdefghijklmnopqrstuvwxyzABCDEFGH must not leak",
            ),
            artifact(
                published_path,
                {
                    "id": "WBL-PRD-PUBLISHED",
                    "title": "Published but approved ledger",
                    "status": "published",
                    "target_repos": "[payments-api]",
                    "precision_mode": "on",
                    "grilled": "docs/grills/published.md",
                    "created": "2026-06-02",
                    "epic": "epic-payments",
                },
            ),
        ]
        approved = {"entries": [{"path": published_path}, {"path": missing_path}]}
        published = {"entries": [{"path": published_path}]}

        output = scan_analytics(cfg(), inventory(artifacts=artifacts, approved=approved, published=published), prs(), now=NOW)

        finding_types = {finding["type"] for finding in output["findings"]}
        self.assertIn("approved_ledger_missing_file", finding_types)
        self.assertIn("file_status_not_in_ledger", finding_types)
        self.assertIn("ledger_status_disagrees", finding_types)
        serialized = json.dumps(output)
        self.assertNotIn("artifact body must not leak", serialized)
        self.assertNotIn("ghp_abcdefghijklmnopqrstuvwxyzABCDEFGH", serialized)

    def test_prd_funnel_missing_target_repos_stale_and_grill_precision_findings(self):
        draft_path = "product/outputs/prds/WBL-PRD-DRAFT.md"
        published_path = "product/outputs/prds/WBL-PRD-PUBLISHED.md"
        approved_path = "product/outputs/prds/WBL-PRD-APPROVED.md"
        artifacts = [
            artifact(draft_path, {"id": "WBL-PRD-DRAFT", "title": "Old Draft", "status": "draft", "created": "2026-05-01", "epic": "epic-payments"}),
            artifact(
                published_path,
                {
                    "id": "WBL-PRD-PUBLISHED",
                    "title": "Published PRD",
                    "status": "published",
                    "target_repos": "[payments-api]",
                    "precision_mode": "on",
                    "grilled": "docs/grills/published.md",
                    "created": "2026-06-02",
                    "epic": "epic-payments",
                },
            ),
            artifact(
                approved_path,
                {
                    "id": "WBL-PRD-APPROVED",
                    "title": "Approved PRD",
                    "status": "approved",
                    "target_repos": "[payments-api]",
                    "precision_mode": "on",
                    "grilled": "docs/grills/approved.md",
                    "created": "2026-06-03",
                    "epic": "epic-payments",
                },
            ),
        ]
        output = scan_analytics(
            cfg(),
            inventory(
                artifacts=artifacts,
                approved={"entries": [{"path": approved_path}]},
                published={"entries": [{"path": published_path}]},
            ),
            prs(),
            now=NOW,
        )

        metrics = output["workbench_metrics"][0]
        self.assertEqual(metrics["prd_funnel"], {"draft": 1, "published": 1, "approved": 1, "rejected": 0, "total": 3})
        self.assertEqual(metrics["stale_draft_count"], 1)
        finding_types = {finding["type"] for finding in output["findings"]}
        self.assertIn("missing_target_repos", finding_types)
        self.assertIn("stale_draft", finding_types)
        self.assertIn("missing_grill_receipt", finding_types)
        self.assertIn("precision_mode_missing", finding_types)

    def test_tier_one_evidence_when_approved_planning_artifacts_exist_without_pr_evidence(self):
        prd_path = "product/outputs/prds/WBL-PRD-ALPHA.md"
        spec_path = "engineering/outputs/specs/WBL-ENG-ALPHA.md"
        tdd_path = "engineering/outputs/tdd/WBL-TDD-ALPHA.md"
        artifacts = [
            artifact(prd_path, {"id": "WBL-PRD-ALPHA", "title": "Alpha", "status": "approved", "target_repos": "[payments-api]", "precision_mode": "on", "grilled": "docs/grills/a.md", "created": "2026-06-01", "epic": "epic-payments"}),
            artifact(spec_path, {"id": "WBL-ENG-ALPHA", "title": "Alpha Spec", "status": "approved", "prd": "WBL-PRD-ALPHA", "target_repos": "[payments-api]", "precision_mode": "on", "grilled": "docs/grills/e.md", "created": "2026-06-02", "epic": "epic-payments"}),
            artifact(tdd_path, {"id": "WBL-TDD-ALPHA", "title": "Alpha TDD", "status": "approved", "prd_id": "WBL-PRD-ALPHA", "target_repos": "[payments-api]", "precision_mode": "on", "grilled": "docs/grills/t.md", "created": "2026-06-02", "epic": "epic-payments"}),
        ]
        approved = {"entries": [{"path": prd_path}, {"path": spec_path}, {"path": tdd_path}]}

        output = scan_analytics(cfg(), inventory(artifacts=artifacts, approved=approved), prs(), now=NOW)

        evidence = output["epic_evidence"][0]
        self.assertEqual(evidence["tier"], "tier_1_planning_complete")
        self.assertEqual(evidence["pr_urls"], [])
        coverage = output["prd_coverage"][0]
        self.assertEqual(coverage["prd_id"], "WBL-PRD-ALPHA")
        self.assertTrue(coverage["coverage"]["eng_spec"])
        self.assertTrue(coverage["coverage"]["tdd"])

    def test_tier_three_evidence_for_merged_known_ai_prs_in_target_repos_includes_urls(self):
        prd_path = "product/outputs/prds/WBL-PRD-ALPHA.md"
        artifacts = [
            artifact(prd_path, {"id": "WBL-PRD-ALPHA", "title": "Alpha", "status": "approved", "target_repos": "[payments-api]", "precision_mode": "on", "grilled": "docs/grills/a.md", "created": "2026-06-01", "epic": "epic-payments"})
        ]
        approved = {"entries": [{"path": prd_path}]}

        output = scan_analytics(cfg(), inventory(artifacts=artifacts, approved=approved), prs(known_ai_pr(42)), now=NOW)

        evidence = output["epic_evidence"][0]
        self.assertEqual(evidence["tier"], "tier_3_code_merged")
        self.assertEqual(evidence["pr_urls"], [f"https://github.example/{ORG}/payments-api/pull/42"])
        self.assertTrue(output["prd_coverage"][0]["coverage"]["pr_evidence"])

    def test_template_behind_and_graphify_precision_tool_health(self):
        output = scan_analytics(cfg(["--latest-template-version", "2026.06.05"]), inventory(), prs(), now=NOW)

        health = output["template_health"][0]
        self.assertEqual(health["workbench_repo"], "wb-payments")
        self.assertEqual(health["template_version"], "2026.06.01")
        self.assertEqual(health["latest_template_version"], "2026.06.05")
        self.assertEqual(health["drift_status"], "behind")
        self.assertEqual(health["graphify_coverage"], {"registered_repo_count": 2, "graphified_count": 1, "ratio": 0.5})
        self.assertEqual(health["precision_mode"], "on")

    def test_clean_data_quality_when_files_ledgers_and_metadata_align(self):
        prd_path = "product/outputs/prds/WBL-PRD-CLEAN.md"
        artifacts = [
            artifact(prd_path, {"id": "WBL-PRD-CLEAN", "title": "Clean", "status": "approved", "target_repos": "[payments-api]", "precision_mode": "on", "grilled": "docs/grills/clean.md", "created": "2026-06-01", "epic": "epic-payments"})
        ]
        output = scan_analytics(cfg(), inventory(artifacts=artifacts, approved={"entries": [{"path": prd_path}]}), prs(), now=NOW)

        self.assertEqual(output["data_quality"]["status"], "clean")
        self.assertEqual(output["data_quality"]["finding_count"], 0)
        self.assertEqual(output["workbench_metrics"][0]["data_quality"]["status"], "clean")

    def test_fetches_artifact_paths_from_verified_workbench_repos_and_preserves_unknown_shapes(self):
        prd_path = "product/outputs/prds/WBL-PRD-FETCHED.md"
        unknown_path = "product/outputs/prds/random-notes.txt"
        workbenches = [
            {"repo": "wb-payments", "full_name": f"{ORG}/wb-payments", "classification": "verified_workbench", "default_branch": "main", "label": "Payments", "template_version": "2026.06.01", "approved": {"entries": []}, "published": {"entries": []}, "rejected": {"entries": []}},
            {"repo": "wb-probable", "full_name": f"{ORG}/wb-probable", "classification": "probable_workbench", "default_branch": "main", "label": "Probable", "template_version": "2026.06.01", "approved": {"entries": []}, "published": {"entries": []}, "rejected": {"entries": []}},
        ]
        client = FakeArtifactClient(
            dirs={
                ("wb-payments", "product/outputs/prds/"): [
                    {"path": prd_path, "type": "file"},
                    {"path": unknown_path, "type": "file"},
                ]
            },
            texts={
                ("wb-payments", prd_path): artifact(prd_path, {"id": "WBL-PRD-FETCHED", "title": "Fetched", "status": "draft", "target_repos": "[payments-api]", "precision_mode": "on", "grilled": "docs/grills/fetched.md", "created": "2026-06-04", "epic": "epic-payments"})["content"],
                ("wb-payments", unknown_path): "notes without metadata",
            },
        )

        output = scan_analytics(cfg(), inventory(artifacts=None, workbenches=workbenches), prs(), client=client, now=NOW)

        requested_repos = {repo for _org, repo, _path, _ref in client.directory_requests}
        self.assertEqual(requested_repos, {"wb-payments"})
        requested_roots = {path for _org, _repo, path, _ref in client.directory_requests}
        self.assertTrue(set(ARTIFACT_ROOTS) <= requested_roots)
        self.assertIn("WBL-PRD-FETCHED", {artifact["id"] for artifact in output["artifact_metrics"]})
        self.assertIn("unknown_artifact_shape", {finding["type"] for finding in output["findings"]})


if __name__ == "__main__":
    unittest.main()
