# WBL-PRD-002 implementation notes

## Scope delivered

This implementation covers only WBL-PRD-002: AI PR attribution and delivery signals. It consumes the WBL-PRD-001 inventory model instead of re-running or duplicating inventory discovery.

## Main modules

| Module | Responsibility |
| --- | --- |
| `workbench_lens.config` | Adds PR attribution config: inventory/output paths, 90-day/all-time mode, AI aliases, non-person accounts, marker regexes. |
| `workbench_lens.github_client` | Adds read-only GraphQL PR listing with PR metadata, labels, reviews, and commit message/author evidence. |
| `workbench_lens.pr_attribution` | Resolves repo scope from inventory, fetches PRs, applies window filtering, classifies PRs, redacts excerpts, and assembles `data/prs.json`. |
| `workbench_lens.cli` | Adds `prs` command while keeping inventory scan as the default command. |

## Acceptance criteria coverage

| PRD acceptance criterion | Fixture coverage |
| --- | --- |
| Configured ralph author is `known_ai` with `author_match` | `test_classification_scoring_branches_keep_known_suspected_human_and_unknown_separate` |
| Human author with ralph body marker is `known_ai` with `body_marker` | `test_classification_scoring_branches_keep_known_suspected_human_and_unknown_separate` |
| `github-actions` with no AI marker is unknown automation, not known AI | `test_classification_scoring_branches_keep_known_suspected_human_and_unknown_separate` |
| AI-pattern branch without strong marker is `suspected_ai` below known threshold | `test_classification_scoring_branches_keep_known_suspected_human_and_unknown_separate` |
| Registered repo 404 records `registered_repo_inaccessible` and continues | `test_scan_fetches_verified_workbench_and_registered_repos_records_inaccessible_and_90_day_counts` |
| Default 90-day window includes only PRs created, updated, or merged inside window | `test_scan_fetches_verified_workbench_and_registered_repos_records_inaccessible_and_90_day_counts` |
| All-time mode includes all fetched PRs and records `time_window: all` | `test_all_time_mode_includes_all_fetched_prs_and_records_all_window` |
| Config alias changes reclassification without code changes | `test_configured_alias_reclassifies_without_code_changes` |
| Fixture with known, suspected, human, unknown aggregates exactly | `test_scan_fetches_verified_workbench_and_registered_repos_records_inaccessible_and_90_day_counts` |
| Body excerpts are capped and token-like strings redacted | `test_output_caps_and_redacts_pr_body_excerpts` |
| Title and commit-message scoring branches are covered | `test_classification_scoring_branches_keep_known_suspected_human_and_unknown_separate` |

## Output privacy

- PR body excerpts are capped at 500 characters.
- Commit message excerpts are capped at 200 characters.
- GitHub token formats and key/value secrets such as `token=...` are redacted before writing JSON.
- Token discovery remains in memory via `GITHUB_TOKEN`, `GH_TOKEN`, or `gh auth token`.
- No write APIs are used.

## Local verification

```zsh
python3 -m unittest discover -s tests -v
python3 -m compileall workbench_lens tests
python3 -m workbench_lens --help
python3 -m workbench_lens prs --help
```
