# WBL-PRD-001 implementation notes

## Scope delivered

This implementation covers only WBL-PRD-001: workbench discovery and inventory. It does not implement PR attribution, artifact analytics, or dashboard rendering.

## Main modules

| Module | Responsibility |
| --- | --- |
| `workbench_lens.config` | Loads effective config with CLI > env > config file > defaults precedence. |
| `workbench_lens.github_client` | Read-only GitHub REST client for org repo listing and contents reads. |
| `workbench_lens.project_conf` | Safe data parser for stable `project.conf` fields. It never executes shell. |
| `workbench_lens.inventory` | Candidate filtering, contents verification, classification, findings, inventory JSON assembly. |
| `workbench_lens.cli` | CLI entry point and deterministic exit codes. |

## Acceptance criteria coverage

| PRD acceptance criterion | Fixture coverage |
| --- | --- |
| Defaults consider `wb-` and `workbench-` candidates | `test_default_prefixes_consider_wb_and_workbench_candidates` |
| Config file prefix `planning-` replaces defaults while topic still matches | `test_config_file_prefixes_replace_defaults_and_topic_still_matches` |
| `WORKBENCH_LENS_REPO_PREFIXES` records all env prefixes | `test_env_repo_prefixes_are_recorded_in_effective_config` |
| CLI prefix overrides env and records source `cli` | `test_cli_repo_prefix_wins_over_env_and_records_cli_source` |
| Topic + `project.conf` + manifest classify verified | `test_topic_project_conf_and_manifest_classify_verified_workbench` |
| Missing template version emits finding without losing classification | `test_missing_template_version_emits_finding_without_losing_classification` |
| Unparsable `project.conf` continues org scan and emits finding | `test_unparsable_project_conf_scan_continues_and_emits_finding` |
| Archived workbench remains included but excluded from active counts | `test_archived_workbench_is_included_but_excluded_from_active_count` |
| 500 repos / 100 candidates scan without full cloning | `test_large_fixture_scans_candidates_without_full_clone` |
| Output shape and data-quality findings include missing topic, prefix mismatch, and missing config | `test_inventory_output_shape_and_data_quality_findings` |
| Safe parser never executes config | `test_project_conf_parser_is_safe_and_does_not_execute_shell` |

## Security notes

- Token sources are `GITHUB_TOKEN`, `GH_TOKEN`, or `gh auth token`.
- Tokens are kept in memory only and used as HTTP authorization headers.
- Inventory JSON does not include token fields.
- The CLI does not print tokens.
- `project.conf` parsing uses lexical parsing only. Command substitution such as `$(...)` is returned as literal text.

## Local verification

```zsh
python3 -m unittest discover -s tests -v
python3 -m compileall workbench_lens tests
python3 -m workbench_lens --help
```
