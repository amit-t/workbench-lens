import json
import os
import tempfile
import unittest
from pathlib import Path

from workbench_lens.config import load_config
from workbench_lens.inventory import scan_inventory
from workbench_lens.project_conf import parse_project_conf


PROJECT_CONF = '''
WORKBENCH_LABEL="Payments Workbench"
WORKBENCH_REPO="https://github.example/org/wb-payments"
TEMPLATE_UPSTREAM="https://github.example/templates/ai-workbench"
GRAPHIFY_MODE="auto"
PRECISION_MODE="on"
REPOS=(
  "payments-api|https://github.example/org/payments-api|primary|python|true"
  "payments-ui|https://github.example/org/payments-ui|supporting|typescript|false"
)
'''


class FakeGitHubClient:
    def __init__(self, repos, contents_by_repo):
        self._repos = repos
        self._contents_by_repo = contents_by_repo
        self.list_calls = []
        self.content_requests = []
        self.clone_requests = []

    def list_org_repos(self, org):
        self.list_calls.append(org)
        return list(self._repos)

    def get_repo_text(self, org, repo, path, ref=None):
        self.content_requests.append((org, repo, path, ref))
        return self._contents_by_repo.get(repo, {}).get(path)

    def clone_repo(self, *args, **kwargs):  # must never be called by WBL-PRD-001 scanner
        self.clone_requests.append((args, kwargs))
        raise AssertionError("scanner must not clone repositories")


class WblPrd001Tests(unittest.TestCase):
    def repo(self, name, topics=None, archived=False):
        return {
            "name": name,
            "full_name": f"Invenco-Cloud-Systems-ICS/{name}",
            "html_url": f"https://github.example/Invenco-Cloud-Systems-ICS/{name}",
            "topics": list(topics or []),
            "archived": archived,
            "default_branch": "main",
            "visibility": "private",
            "created_at": "2026-01-01T00:00:00Z",
            "pushed_at": "2026-06-01T00:00:00Z",
            "owner": {"login": "Invenco-Cloud-Systems-ICS", "type": "Organization"},
        }

    def cfg(self, **overrides):
        config = load_config(
            argv=["--org", overrides.pop("org", "Invenco-Cloud-Systems-ICS")],
            env=overrides.pop("env", {}),
            config_path=overrides.pop("config_path", None),
        )
        for key, value in overrides.items():
            setattr(config, key, value)
        return config

    def test_default_prefixes_consider_wb_and_workbench_candidates(self):
        client = FakeGitHubClient(
            repos=[self.repo("wb-alpha"), self.repo("workbench-beta"), self.repo("service-api")],
            contents_by_repo={},
        )

        inventory = scan_inventory(self.cfg(), client, fetched_at="2026-06-05T00:00:00Z")

        self.assertEqual(
            [wb["repo"] for wb in inventory["workbenches"]],
            ["wb-alpha", "workbench-beta"],
        )
        self.assertEqual(inventory["config_effective"]["repo_prefixes"], ["wb-", "workbench-"])

    def test_config_file_prefixes_replace_defaults_and_topic_still_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_file = Path(tmp) / "workbench-lens.config.json"
            config_file.write_text(
                json.dumps({"org": "Invenco-Cloud-Systems-ICS", "repo_prefixes": ["planning-"]}),
                encoding="utf-8",
            )
            client = FakeGitHubClient(
                repos=[
                    self.repo("planning-roadmap"),
                    self.repo("wb-legacy"),
                    self.repo("service-topic", topics=["ai-workbench"]),
                ],
                contents_by_repo={},
            )

            inventory = scan_inventory(load_config(argv=[], env={}, config_path=config_file), client, fetched_at="now")

        self.assertEqual([wb["repo"] for wb in inventory["workbenches"]], ["planning-roadmap", "service-topic"])
        self.assertEqual(inventory["config_effective"]["repo_prefixes"], ["planning-"])
        self.assertEqual(inventory["config_effective"]["sources"]["repo_prefixes"], "config")

    def test_env_repo_prefixes_are_recorded_in_effective_config(self):
        config = load_config(
            argv=["--org", "Invenco-Cloud-Systems-ICS"],
            env={"WORKBENCH_LENS_REPO_PREFIXES": "wb-,workbench-,planning-"},
            config_path=None,
        )

        self.assertEqual(config.repo_prefixes, ["wb-", "workbench-", "planning-"])
        self.assertEqual(config.sources["repo_prefixes"], "env")

    def test_cli_repo_prefix_wins_over_env_and_records_cli_source(self):
        config = load_config(
            argv=["--org", "Invenco-Cloud-Systems-ICS", "--repo-prefix", "workbench-"],
            env={"WORKBENCH_LENS_REPO_PREFIXES": "wb-,planning-"},
            config_path=None,
        )

        self.assertEqual(config.repo_prefixes, ["workbench-"])
        self.assertEqual(config.sources["repo_prefixes"], "cli")

    def test_topic_project_conf_and_manifest_classify_verified_workbench(self):
        client = FakeGitHubClient(
            repos=[self.repo("wb-payments", topics=["ai-workbench"])],
            contents_by_repo={
                "wb-payments": {
                    ".workbench-manifest.json": json.dumps({"schema": "ai-workbench", "version": 1}),
                    "project.conf": PROJECT_CONF,
                    ".workbench-state/template-version.json": json.dumps({"template_version": "2026.06.01"}),
                }
            },
        )

        inventory = scan_inventory(self.cfg(), client, fetched_at="now")

        wb = inventory["workbenches"][0]
        self.assertEqual(wb["classification"], "verified_workbench")
        self.assertEqual(wb["label"], "Payments Workbench")
        self.assertEqual(wb["template_version"], "2026.06.01")
        self.assertEqual([repo["name"] for repo in inventory["registered_repos"]], ["payments-api", "payments-ui"])

    def test_missing_template_version_emits_finding_without_losing_classification(self):
        client = FakeGitHubClient(
            repos=[self.repo("wb-payments", topics=["ai-workbench"])],
            contents_by_repo={
                "wb-payments": {
                    ".workbench-manifest.json": json.dumps({"schema": "ai-workbench"}),
                    "project.conf": PROJECT_CONF,
                }
            },
        )

        inventory = scan_inventory(self.cfg(), client, fetched_at="now")

        self.assertEqual(inventory["workbenches"][0]["classification"], "verified_workbench")
        self.assertIn("missing_template_version", {finding["type"] for finding in inventory["findings"]})

    def test_unparsable_project_conf_scan_continues_and_emits_finding(self):
        client = FakeGitHubClient(
            repos=[self.repo("wb-bad"), self.repo("wb-good")],
            contents_by_repo={
                "wb-bad": {
                    ".workbench-manifest.json": json.dumps({"schema": "ai-workbench"}),
                    "project.conf": 'WORKBENCH_LABEL="unterminated\n',
                    ".workbench-state/template-version.json": json.dumps({"template_version": "2026.06.01"}),
                },
                "wb-good": {
                    ".workbench-manifest.json": json.dumps({"schema": "ai-workbench"}),
                    "project.conf": PROJECT_CONF,
                    ".workbench-state/template-version.json": json.dumps({"template_version": "2026.06.01"}),
                },
            },
        )

        inventory = scan_inventory(self.cfg(), client, fetched_at="now")

        self.assertEqual([wb["repo"] for wb in inventory["workbenches"]], ["wb-bad", "wb-good"])
        self.assertIn("project_conf_parse_failed", {finding["type"] for finding in inventory["findings"]})

    def test_archived_workbench_is_included_but_excluded_from_active_count(self):
        client = FakeGitHubClient(
            repos=[self.repo("wb-old", topics=["ai-workbench"], archived=True), self.repo("wb-new", topics=["ai-workbench"])],
            contents_by_repo={
                "wb-old": {".workbench-manifest.json": "{}", "project.conf": PROJECT_CONF},
                "wb-new": {".workbench-manifest.json": "{}", "project.conf": PROJECT_CONF},
            },
        )

        inventory = scan_inventory(self.cfg(), client, fetched_at="now")

        self.assertEqual(len(inventory["workbenches"]), 2)
        self.assertTrue(next(wb for wb in inventory["workbenches"] if wb["repo"] == "wb-old")["archived"])
        self.assertEqual(inventory["summary"]["workbench_count"], 2)
        self.assertEqual(inventory["summary"]["active_workbench_count"], 1)
        self.assertIn("archived_repo", {finding["type"] for finding in inventory["findings"]})

    def test_large_fixture_scans_candidates_without_full_clone(self):
        repos = [self.repo(f"service-{i:03d}") for i in range(400)] + [self.repo(f"wb-{i:03d}") for i in range(100)]
        contents = {f"wb-{i:03d}": {".workbench-manifest.json": "{}", "project.conf": PROJECT_CONF} for i in range(100)}
        client = FakeGitHubClient(repos=repos, contents_by_repo=contents)

        inventory = scan_inventory(self.cfg(), client, fetched_at="now")

        self.assertEqual(len(inventory["workbenches"]), 100)
        self.assertEqual(client.clone_requests, [])
        self.assertEqual(len(client.content_requests), 100 * 5)
        self.assertEqual(inventory["api_usage"]["repo_list_requests"], 1)


    def test_inventory_output_shape_and_data_quality_findings(self):
        client = FakeGitHubClient(
            repos=[
                self.repo("wb-missing-topic"),
                self.repo("service-topic-only", topics=["ai-workbench"]),
            ],
            contents_by_repo={
                "wb-missing-topic": {".workbench-manifest.json": "{}"},
                "service-topic-only": {},
            },
        )

        inventory = scan_inventory(self.cfg(), client, fetched_at="now")

        self.assertEqual(
            {"org", "fetched_at", "config_effective", "workbenches", "registered_repos", "findings", "api_usage"}
            <= set(inventory),
            True,
        )
        findings_by_type = {finding["type"] for finding in inventory["findings"]}
        self.assertIn("missing_topic", findings_by_type)
        self.assertIn("prefix_mismatch", findings_by_type)
        self.assertIn("missing_project_conf", findings_by_type)
        for finding in inventory["findings"]:
            self.assertEqual({"severity", "workbench_repo", "type", "message", "evidence"} <= set(finding), True)

    def test_project_conf_parser_is_safe_and_does_not_execute_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "pwned"
            parsed = parse_project_conf(
                f'WORKBENCH_LABEL="$(touch {marker})"\n'
                'REPOS=("api|https://github.example/org/api|primary|python|true")\n'
            )

            self.assertFalse(marker.exists())
            self.assertEqual(parsed.label, f"$(touch {marker})")
            self.assertEqual(parsed.repos[0].graphified, True)


if __name__ == "__main__":
    unittest.main()
