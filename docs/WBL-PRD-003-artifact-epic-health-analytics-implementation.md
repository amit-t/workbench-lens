# WBL-PRD-003 implementation notes

## Scope delivered

This implementation covers only WBL-PRD-003: artifact, epic, and health analytics. It consumes WBL-PRD-001 inventory data and WBL-PRD-002 PR attribution data, then emits `data/analytics.json`. WBL-PRD-004 dashboard UX remains out of scope.

## Main modules

| Module | Responsibility |
| --- | --- |
| `workbench_lens.config` | Adds analytics output path, stale thresholds, and latest template version config. |
| `workbench_lens.github_client` | Adds read-only directory listing used to fetch artifact paths from verified workbench repos. |
| `workbench_lens.analytics` | Parses artifact metadata, reconciles ledgers, computes lifecycle/tool/template/epic health, and writes body-free analytics rows. |
| `workbench_lens.cli` | Adds `analytics` command consuming `data/workbenches.json` and `data/prs.json`. |

## Acceptance criteria coverage

| PRD acceptance criterion | Fixture coverage |
| --- | --- |
| Approved ledger entry whose artifact file is missing emits `approved_ledger_missing_file` | `test_ledger_drift_findings_missing_file_file_not_in_ledger_and_disagreement` |
| Artifact `status: approved` without approved ledger entry emits `file_status_not_in_ledger` | `test_ledger_drift_findings_missing_file_file_not_in_ledger_and_disagreement` |
| Draft/published/approved PRD funnel counts match fixture counts | `test_prd_funnel_missing_target_repos_stale_and_grill_precision_findings` |
| Missing `target_repos` emits `missing_target_repos`; unknown targets emit `target_repo_unknown` by parser rule | `test_prd_funnel_missing_target_repos_stale_and_grill_precision_findings` |
| Approved planning artifacts without PR evidence produce `tier_1_planning_complete` | `test_tier_one_evidence_when_approved_planning_artifacts_exist_without_pr_evidence` |
| Merged known-AI PRs in target repos produce `tier_3_code_merged` and PR URLs | `test_tier_three_evidence_for_merged_known_ai_prs_in_target_repos_includes_urls` |
| Template version behind configured latest reports drift `behind` | `test_template_behind_and_graphify_precision_tool_health` |
| Stale draft older than 14 days increments stale draft count and emits finding | `test_prd_funnel_missing_target_repos_stale_and_grill_precision_findings` |
| Missing grill metadata emits `missing_grill_receipt` but artifact remains counted | `test_prd_funnel_missing_target_repos_stale_and_grill_precision_findings` |
| Clean ledgers/files/metadata produce `data_quality.status = clean` | `test_clean_data_quality_when_files_ledgers_and_metadata_align` |
| Fetches artifact roots from verified workbenches and preserves unknown shapes | `test_fetches_artifact_paths_from_verified_workbench_repos_and_preserves_unknown_shapes` |

## Output privacy

- Artifact contents are parsed only for metadata; body text is not copied into `data/analytics.json`.
- Analytics consumes PR output after WBL-PRD-002 redaction. It does not re-fetch or log PR body tokens.
- GitHub tokens stay in memory through the existing client flow and are never serialized.
- `data/` remains gitignored because analytics contains confidential repo, artifact, and PR metadata.

## Local verification

```zsh
python3 -m unittest tests/test_wbl_prd_003.py -v
python3 -m unittest discover -s tests -v
python3 -m compileall workbench_lens tests
python3 -m workbench_lens --help
python3 -m workbench_lens prs --help
python3 -m workbench_lens analytics --help
```
