---
id: WBL-PRD-002
title: AI PR attribution and delivery signals
status: draft
created: 2026-06-04
owner: amit-t
epic: WBL-EPIC-001
epic_context_path: docs/EPIC-WBL-001-workbench-lens.md
scope: service
target_repos: [workbench-lens]
precision_mode: on
source_grill: docs/grills/2026-06-04-1622-workbench-lens-dashboard-deep.md
sequence: 2
depends_on: [WBL-PRD-001]
---

# WBL-PRD-002: AI PR attribution and delivery signals

## 1. Problem

Amit wants to know how many PRs AI wrote and how workbench-driven delivery is changing. Direct author matching is not enough because ralph, Claude, Devin, Codex, service accounts, branch names, labels, and PR body markers vary by team. A binary answer without evidence would create mistrust.

## 2. Goal

Classify PRs across discovered workbench repos and registered code repos into known AI, suspected AI, and human or unknown, with evidence reasons and confidence scores visible in the data model.

## 3. Users and stakeholders

- Primary: Workbench owner, reviews AI contribution volume and confidence by workbench and repo.
- Secondary: Engineering manager, checks team-level delivery signals without individual contributor leaderboards.
- Affected: Developers and QA engineers, need ambiguous PRs shown as uncertain instead of misattributed.

## 4. Scope

### In scope

- PR fetch for verified workbench repos and registered code repos from WBL-PRD-001 inventory.
- Time-window filtering with last 90 days default and all-time toggle support.
- Configurable AI agent aliases and non-person accounts.
- Confidence scoring from multiple evidence sources.
- Separate counts for `known_ai`, `suspected_ai`, `human`, and `unknown`.
- Evidence reasons per classified PR.
- Merged PR counts, open PR counts, merge latency, review count, and target repo breakdown.
- Read-only operation.

### Out of scope

- Editing PR labels or comments.
- Creating issues from adoption findings.
- Ranking individual human contributors.
- Full commit history mining beyond PR-linked commits needed for attribution evidence.
- Billing or ROI estimates.

## 5. Functional requirements

### FR-1: Repo scope

Lens fetches PRs for:

- Each verified workbench repo.
- Each registered code repo listed in parsed `project.conf` entries.

If a registered repo is inaccessible, Lens emits finding `registered_repo_inaccessible` and continues.

### FR-2: API strategy

Lens uses GraphQL for PR lists and PR metadata when it reduces pagination. REST remains acceptable for commit detail or contents reads when GraphQL is less direct.

Minimum PR fields:

- PR number, title, URL, repo, base branch, head branch.
- Author login and type.
- Created, updated, merged, closed timestamps.
- Merge commit SHA when available.
- Labels.
- Body excerpt or marker fields.
- Review count and requested review count when available.
- Commit authors or commit messages when fetched for attribution evidence.

### FR-3: Agent taxonomy config

Default recognized AI or automation identities include:

- ralph-related accounts or markers.
- Claude-related accounts or markers.
- Devin-related accounts or markers.
- Codex-related accounts or markers.
- `github-actions` and other service accounts in a configurable non-person list.

Config supports:

- `ai_aliases`: logins, bot names, or marker strings that count as AI evidence.
- `non_people`: service accounts excluded from human contributor counts.
- `marker_patterns`: PR body, branch, title, and commit-message regexes.

### FR-4: Confidence scoring

Every PR gets:

- `classification`: `known_ai`, `suspected_ai`, `human`, or `unknown`.
- `confidence`: 0 to 100.
- `reasons[]`: concrete evidence strings.

Minimum scoring rules:

| Evidence | Effect |
| --- | --- |
| Author login matches configured AI identity | Strong known-AI evidence. |
| PR body contains ralph, Claude, Devin, or Codex marker | Strong known-AI evidence. |
| Branch name matches configured AI pattern | Medium suspected-AI evidence. |
| Commit trailers or messages contain agent marker | Strong known-AI evidence. |
| Author is non-person but no AI marker exists | Unknown automation, not AI by default. |
| Human author with no marker | Human or unknown depending on repo policy. |

### FR-5: Ambiguity handling

Ambiguous PRs are not forced into AI or human buckets. Dashboard data exposes `suspected_ai` separately, including the reason and confidence.

### FR-6: Delivery metrics output

Lens writes `data/prs.json` with:

- PR list.
- Counts by org, workbench, registered repo, classification, state, and time window.
- Merge latency distribution.
- AI PR ratio using known AI only and known plus suspected AI.
- Data-quality findings.

## 6. Acceptance criteria

- [ ] Given a PR authored by a configured ralph account, when PRs are classified, then it is `known_ai` with reason `author_match`.
- [ ] Given a PR authored by a human but body contains a configured ralph marker, when PRs are classified, then it is `known_ai` with reason `body_marker`.
- [ ] Given a PR from `github-actions` with no AI marker, when PRs are classified, then it is `unknown` or non-person automation, not `known_ai`.
- [ ] Given a branch name matching an AI pattern but no other marker, when PRs are classified, then it is `suspected_ai` with confidence below known-AI threshold.
- [ ] Given a workbench registered repo that returns 404, when scan runs, then Lens records finding `registered_repo_inaccessible` and continues other repos.
- [ ] Given a 90-day default window, when output is generated, then PR counts include only PRs created, updated, or merged inside the window per documented rule.
- [ ] Given all-time mode, when output is generated, then PR counts include all fetched PRs and record `time_window: all`.
- [ ] Given config aliases, when an alias changes, then the same fixture PR reclassifies without code changes.
- [ ] Given a fixture with known, suspected, human, and unknown PRs, then aggregate counts match fixture expectations exactly.

## 7. Non-functional requirements

| Category | Requirement |
| --- | --- |
| Latency | PR scan completes in under 15 minutes for 500 repos and 10,000 PRs, excluding GitHub rate-limit waits. |
| Availability | No hosted SLO in MVP. Local scan retries transient GitHub failures and emits deterministic findings for persistent errors. |
| Throughput | Supports 10,000 PRs in a 90-day org window without browser-side heavy computation. |
| Security | PR body excerpts are capped and secrets are redacted before storage. Tokens never appear in output. |
| Data classification | PR titles, bodies, labels, and repo names are confidential org data. |
| Residency | Output stays local unless user copies or publishes it. |
| Compliance | No individual ranking. Team and workbench aggregate views are default. |

## 8. Dependencies

- WBL-PRD-001 inventory output.
- GitHub GraphQL access for PR metadata.
- Config for AI aliases, non-person accounts, and marker patterns.
- Known ralph PR body or footer markers once available from real repos.

## 9. Rollout plan

| Stage | Cohort | Gate | Rollback |
| --- | --- | --- | --- |
| Alpha | Amit classifies PRs in one org. | Manual spot check of 30 PRs shows no known human PR marked as known AI. | Disable marker pattern causing false positives. |
| Beta | 2 teams compare Lens output against remembered AI PRs. | Known-AI precision above 95% on reviewed sample. | Show PR metrics as suspected-only until rules are corrected. |
| MVP | Dashboard displays known and suspected separately. | Users can click every metric to see classification reasons. | Hide AI PR ratio cards and keep raw PR table. |

## 10. Metrics

- Known AI PR count by workbench, repo, month, and agent family.
- Suspected AI PR count and confidence distribution.
- Human or unknown PR count.
- AI PR merge rate and median merge latency.
- Registered code repos with no PR access.
- Classification review sample precision.

## 11. Done when

Done means Lens can fetch PR metadata for workbench and registered code repos, classify PRs with confidence and reasons, separate suspected from known AI, honor alias config, exclude non-person accounts from human counts, and pass fixture tests for all classification branches.
