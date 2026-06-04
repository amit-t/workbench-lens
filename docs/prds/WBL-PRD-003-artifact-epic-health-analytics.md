---
id: WBL-PRD-003
title: Artifact, epic, and health analytics
status: draft
created: 2026-06-04
owner: amit-t
epic: WBL-EPIC-001
epic_context_path: docs/EPIC-WBL-001-workbench-lens.md
scope: service
target_repos: [workbench-lens]
precision_mode: on
source_grill: docs/grills/2026-06-04-1622-workbench-lens-dashboard-deep.md
sequence: 3
depends_on: [WBL-PRD-001, WBL-PRD-002]
---

# WBL-PRD-003: Artifact, epic, and health analytics

## 1. Problem

Counting workbench files does not show whether teams follow the lifecycle. The source of truth is split between artifact frontmatter and `.workbench-state/*.json` ledgers. Drift between them is itself a useful signal. Epic completion is weaker without Jira, so Lens needs explicit evidence tiers instead of pretending every approved PRD equals shipped work.

## 2. Goal

Turn workbench artifacts, lifecycle ledgers, PR evidence, and template version state into health metrics that show adoption, blockers, drift, and completed-work evidence per workbench.

## 3. Users and stakeholders

- Primary: Workbench owner, finds stale drafts, unapproved artifacts, missing grill receipts, and template drift.
- Secondary: Engineering manager, checks whether teams progress from PRD to approved downstream artifacts and merged PRs.
- Affected: Product, design, engineering, and QA authors whose artifacts are counted by status and quality signals, not by subjective review.

## 4. Scope

### In scope

- Artifact inventory for PRD, design, engineering, QA, ADR, and epic-context paths.
- Frontmatter or header parsing for `id`, `status`, `target_repos`, `precision_mode`, `grilled`, `created`, and related PRD or epic fields.
- Ledger parsing for `.workbench-state/approved.json`, `published.json`, and `rejected.json`.
- Lifecycle funnel metrics: draft, published, approved, rejected.
- Drift detection between files and ledgers.
- Artifact age and stale-stage detection.
- Grill receipt and precision-mode coverage.
- Target repo coverage and unknown target repo findings.
- Template drift from `.workbench-state/template-version.json` compared to configured template latest.
- Epic completion evidence tiers using local workbench and PR evidence.
- Data-quality badges for every aggregate.

### Out of scope

- Jira API status lookup in MVP.
- Subjective artifact quality scoring by LLM.
- Editing artifacts, ledgers, topics, or repo metadata.
- Running validators inside remote repos.
- Inferring business value or ROI.

## 5. Functional requirements

### FR-1: Artifact inventory

Lens fetches artifact file lists and contents from verified workbench repos. It recognizes these paths:

- `product/context-library/epics/`
- `product/outputs/prds/`
- `design/outputs/screens/`
- `design/outputs/handoffs/`
- `engineering/outputs/specs/`
- `engineering/outputs/tdd/`
- `engineering/outputs/erd/`
- `engineering/outputs/adrs/`
- `qa/outputs/bdd/`
- `qa/outputs/test-plan/`
- `qa/outputs/test-cases/`
- `qa/outputs/test-spec/`
- `qa/outputs/test-erd/`

Unknown files under these paths are preserved in raw inventory with finding `unknown_artifact_shape`.

### FR-2: Ledger reconciliation

Lens parses ledgers and compares them with file frontmatter.

Drift finding examples:

| Finding | Rule |
| --- | --- |
| `approved_ledger_missing_file` | Approved ledger entry path is absent. |
| `file_status_not_in_ledger` | File says `approved` or `published` but ledger lacks matching entry. |
| `ledger_status_disagrees` | Ledger stage and file status disagree. |
| `target_repo_unknown` | Artifact targets a repo not listed in parsed `project.conf`. |
| `missing_grill_receipt` | Draft-producing artifact lacks resolved `grilled` metadata. |
| `precision_mode_missing` | Draft-producing artifact lacks `precision_mode`. |

### FR-3: Lifecycle metrics

For each workbench, Lens computes:

- Artifact counts by type and status.
- PRD funnel from draft to published to approved.
- Downstream coverage per PRD: design, eng spec, TDD, BDD, test plan, test cases, test spec, ralph plan evidence, PR evidence.
- Median age by stage.
- Stale drafts older than configurable threshold, default 14 days.
- Published artifacts awaiting approval older than configurable threshold, default 7 days.
- Rejection counts and reasons when ledger exists.

### FR-4: Epic completion evidence tiers

Without Jira, Lens labels completion with evidence tiers:

| Tier | Meaning |
| --- | --- |
| `tier_0_no_evidence` | Epic or PRD exists but no approved downstream evidence. |
| `tier_1_planning_complete` | PRD and required planning artifacts are approved. |
| `tier_2_execution_started` | Ralph plan or AI PR evidence exists for target repos. |
| `tier_3_code_merged` | Linked or inferred PRs are merged for target repos. |
| `tier_4_jira_confirmed` | Reserved for future Jira integration, not used in MVP. |

The dashboard must not label an epic as complete without showing the tier and evidence.

### FR-5: Template and tool health

Lens computes:

- Workbench template version.
- Days since stamped or upgraded when timestamp exists.
- Latest configured template version.
- Drift status: current, behind, unknown.
- Graphify coverage from `project.conf` registered repos.
- Precision-mode config when available.

### FR-6: Analytics output

Lens writes `data/analytics.json` with:

- `summary`
- `workbench_metrics[]`
- `artifact_metrics[]`
- `prd_coverage[]`
- `epic_evidence[]`
- `template_health[]`
- `findings[]`
- `data_quality`

## 6. Acceptance criteria

- [ ] Given an approved ledger entry whose artifact file is missing, when analytics runs, then finding `approved_ledger_missing_file` is emitted.
- [ ] Given an artifact file with `status: approved` but no approved ledger entry, when analytics runs, then finding `file_status_not_in_ledger` is emitted.
- [ ] Given draft PRDs, published PRDs, and approved PRDs in fixtures, when analytics runs, then funnel counts match fixture expected counts.
- [ ] Given an artifact with missing `target_repos`, when analytics runs, then finding `missing_target_repos` or `target_repo_unknown` is emitted per parser result.
- [ ] Given a PRD with approved planning artifacts but no PR evidence, when analytics runs, then epic evidence is `tier_1_planning_complete`.
- [ ] Given a PRD with merged known-AI PRs in target repos, when analytics runs, then epic evidence is at least `tier_3_code_merged` and includes PR URLs.
- [ ] Given `.workbench-state/template-version.json` behind configured latest, when analytics runs, then template drift status is `behind`.
- [ ] Given a stale draft older than 14 days, when analytics runs, then the workbench gets stale-draft count and finding.
- [ ] Given missing grill metadata on a draft-producing artifact, when analytics runs, then finding `missing_grill_receipt` is emitted but artifact remains counted.
- [ ] Given fixture ledgers and files with no drift, when analytics runs, then data-quality status is `clean`.

## 7. Non-functional requirements

| Category | Requirement |
| --- | --- |
| Latency | Analytics reduction over 20,000 artifacts and 10,000 PRs completes in under 30 seconds after fetch data is local. |
| Availability | Analytics runs offline from cached normalized JSON after ingestion completes. |
| Throughput | Supports 200 workbenches, 20,000 artifacts, 1,000 registered repos, and 10,000 PRs. |
| Security | Artifact bodies are not copied into dashboard output unless needed for required metadata. |
| Data classification | Artifact IDs, titles, owners, repo names, and ledger reasons are confidential org data. |
| Residency | Analytics output stays in local `data/` directory. |
| Compliance | No Jira or regulated customer data fetched in MVP. |

## 8. Dependencies

- WBL-PRD-001 inventory data.
- WBL-PRD-002 PR classification data.
- Workbench artifact shape and lifecycle conventions.
- Configured latest template version source or manually provided version.

## 9. Rollout plan

| Stage | Cohort | Gate | Rollback |
| --- | --- | --- | --- |
| Alpha | One org with known workbenches. | Manual review confirms lifecycle funnel and drift findings are believable. | Hide analytics cards and show raw inventory only. |
| Beta | Teams with active and stale workbenches. | At least 3 actionable blockers found without false claims of completion. | Disable stale thresholds or adjust config. |
| MVP | Internal Lens release. | Fixture suite covers every drift and tier branch. | Pin previous analytics reducer version. |

Config defaults:

- `stale_draft_days=14`
- `published_waiting_days=7`
- `default_time_window_days=90`
- `jira_enabled=false`

## 10. Metrics

- Artifacts created by type, status, workbench, and month.
- Lifecycle conversion rate from draft to approved.
- Published artifacts waiting on approval.
- Stale drafts and stale published artifacts.
- Grill receipt coverage.
- Precision-mode coverage.
- Target repo coverage.
- Template drift count and age.
- Epic evidence tiers.
- Data-quality finding counts.

## 11. Done when

Done means Lens can reconcile artifact files and ledgers, compute lifecycle and health metrics, label epic completion by evidence tier, show template drift, report data-quality findings, and pass fixture tests for clean, missing, stale, drifted, and execution-evidence cases.
