---
id: WBL-PRD-004
title: Local dashboard and report UX
status: draft
created: 2026-06-04
owner: amit-t
epic: WBL-EPIC-001
epic_context_path: docs/EPIC-WBL-001-workbench-lens.md
scope: service
target_repos: [workbench-lens]
precision_mode: on
source_grill: docs/grills/2026-06-04-1622-workbench-lens-dashboard-deep.md
sequence: 4
depends_on: [WBL-PRD-001, WBL-PRD-002, WBL-PRD-003]
---

# WBL-PRD-004: Local dashboard and report UX

## 1. Problem

Workbench owners need a visual lens, not a JSON dump. The dashboard must show org-level health first, then make every number explainable through workbench, repo, artifact, PR, and data-quality drill-downs. It must run locally from an env-flagged org scan and keep credentials and private metadata off hosted services in MVP.

## 2. Goal

Render a local report app that lets a workbench owner identify adoption blockers, AI PR trends, artifact funnel gaps, template drift, and stale workbenches within 5 minutes of opening the dashboard.

## 3. Users and stakeholders

- Primary: Workbench owner, opens the dashboard after a local scan and decides where to intervene.
- Secondary: Engineering manager, filters to team-owned workbenches and reviews aggregate delivery signals.
- Secondary: Developer and QA pair, opens one workbench detail view to fix missing approvals, stale drafts, or routing errors.
- Affected: Executive sponsor, sees trends without individual rankings.

## 4. Scope

### In scope

- Local CLI flow that fetches data, builds precomputed JSON, and starts or builds the dashboard.
- Static dashboard consuming precomputed JSON, inspired by org-journey's `data.json` pattern.
- Optional local preview server.
- Overview scorecards.
- Lifecycle funnel visualization.
- Workbench table with filters and drill-downs.
- PR attribution cards with known and suspected AI separated.
- Artifact and epic analytics views.
- Template drift and data-quality warning badges.
- 90-day default window with all-time toggle.
- Adoption highlights below action items.
- Team and workbench aggregate defaults, no individual leaderboards.
- Exportable static report bundle.

### Out of scope

- Hosted SaaS mode.
- Scheduled background scans.
- GitHub write actions.
- Individual contributor rankings.
- Jira status UI in MVP.
- Mobile-first design.

## 5. Functional requirements

### FR-1: Local run modes

Lens supports these user flows:

```zsh
WORKBENCH_LENS_MODE=local WORKBENCH_LENS_ORG=Invenco-Cloud-Systems-ICS workbench-lens fetch
workbench-lens build
workbench-lens preview
```

The exact binary or package command may change, but the behavior is stable:

- `fetch` writes normalized and analytics JSON.
- `build` writes a static dashboard bundle.
- `preview` serves the dashboard locally.

### FR-2: Dashboard information architecture

Default route order:

1. Action required.
2. Overview.
3. Lifecycle funnel.
4. Workbenches.
5. AI PRs.
6. Artifacts and epics.
7. Template health.
8. Data quality.
9. Adoption highlights.

### FR-3: Overview scorecards

The overview shows:

- Verified workbenches.
- Active workbenches.
- AI PRs, known only.
- AI PRs, known plus suspected.
- Artifacts created.
- Approved PRDs.
- Epic evidence tiers.
- Workbenches behind template latest.
- Action-required findings.
- Last fetched timestamp.

Every scorecard links to the filtered table or chart that produced it.

### FR-4: Lifecycle funnel

The funnel shows counts and conversion rates across:

- Draft.
- Published.
- Approved.
- Rejected.
- Execution evidence started.
- Code merged evidence.

Users can filter by workbench, time window, artifact type, and target repo.

### FR-5: Workbench table and detail view

The workbench table shows:

- Repo name and URL.
- Classification and evidence.
- Owner confidence.
- Prefix matched.
- Topic status.
- Template version and drift.
- Artifact counts.
- PRD funnel status.
- Known and suspected AI PR counts.
- Stale findings.
- Data-quality state.

The detail view shows source evidence without exposing tokens or full artifact bodies.

### FR-6: PR attribution UI

AI PR views show known and suspected AI separately. Each PR row shows classification, confidence, reasons, agent family when known, repo, state, dates, and link to GitHub.

### FR-7: Data-quality warnings

Charts and scorecards show warning badges when data is stale, partial, ambiguous, or drifted. Examples:

- `scan_stale`
- `missing_template_version`
- `project_conf_parse_failed`
- `ledger_drift`
- `pr_attribution_ambiguous`
- `registered_repo_inaccessible`

### FR-8: Adoption highlights

Below action-required sections, Lens shows lightweight highlights adapted from org-journey concepts:

- Workbench timeline.
- Artifact creation heatmap.
- AI PR trend by month.
- Template upgrade progress.
- Most improved workbench by reduced stale findings.

These are never the primary view.

### FR-9: Export bundle

`build` produces a static bundle that can be opened locally or shared intentionally. The bundle includes generated JSON and HTML assets, not tokens or raw API debug snapshots by default.

## 6. Acceptance criteria

- [ ] Given valid generated JSON, when the dashboard opens, then overview scorecards render with last fetched timestamp and no live GitHub calls.
- [ ] Given stale scan data beyond configured threshold, when the dashboard opens, then scorecards and tables show `scan_stale` warning.
- [ ] Given known and suspected AI PRs, when the AI PR view renders, then known and suspected counts are separate and each row shows reasons.
- [ ] Given lifecycle fixture data, when the funnel renders, then draft, published, approved, rejected, execution-started, and code-merged counts match analytics JSON.
- [ ] Given a workbench with template drift, when table renders, then template status is visible and linked to detail evidence.
- [ ] Given ledger drift findings, when overview renders, then action-required count includes them and detail view explains the mismatch.
- [ ] Given default 90-day mode, when user toggles all-time, then charts update from precomputed all-time data without refetching.
- [ ] Given generated static bundle, when opened without network access, then dashboard still renders from local data.
- [ ] Given dashboard HTML and JSON output, when scanned, then no GitHub token value appears.
- [ ] Given private contributor data, when default dashboard opens, then no individual contributor leaderboard is shown.

## 7. Non-functional requirements

| Category | Requirement |
| --- | --- |
| Load time | Dashboard first meaningful render under 2 seconds for 200 workbenches and 20,000 artifacts on a normal laptop. |
| Interaction latency | Filters and drill-down transitions p95 under 300 ms for target data sizes. |
| Availability | Static bundle works offline after data generation. Local preview server is convenience only. |
| Throughput | Supports 200 workbenches, 1,000 registered repos, 20,000 artifacts, and 10,000 PRs in precomputed JSON. |
| Security | No token, auth header, or raw secret appears in dashboard HTML, JS, JSON, logs, or error screens. |
| Data classification | Static bundle contains confidential org metadata and must be treated as internal. |
| Residency | Bundle is written to local filesystem only. |
| Accessibility | Color is not the only status signal. Tables and filters are keyboard usable. |

## 8. Dependencies

- WBL-PRD-001 inventory JSON.
- WBL-PRD-002 PR attribution JSON.
- WBL-PRD-003 analytics JSON.
- Local browser or static file preview.
- Design choices adapted from org-journey: precomputed JSON, timelines, heatmaps, repo grids, and drill-down modals.

## 9. Rollout plan

| Stage | Cohort | Gate | Rollback |
| --- | --- | --- | --- |
| Alpha | Amit opens local dashboard for one org. | Finds 3 actionable blockers in 5 minutes. | Use JSON reports directly and hide dashboard bundle. |
| Beta | 2 to 3 team leads use dashboard in review. | Users can explain every metric by clicking into evidence. | Remove confusing chart or badge until model is fixed. |
| MVP | Internal read-only release in both remotes. | Static bundle passes fixture visual smoke and secret scan. | Pin prior release tag or run fetch-only mode. |

Default flags:

- `WORKBENCH_LENS_MODE=local`
- `WORKBENCH_LENS_DEFAULT_WINDOW_DAYS=90`
- `WORKBENCH_LENS_WRITE_ACTIONS=false`
- `WORKBENCH_LENS_RAW_SNAPSHOTS=false`

## 10. Metrics

- Time from command start to dashboard ready.
- Time from dashboard open to first action-required click.
- Count of action-required findings opened by user.
- Filter usage by workbench, repo, artifact, and time window.
- Dashboard secret-scan pass rate.
- User-reported blocker count per scan.

## 11. Done when

Done means a local user can fetch, build, and preview a static dashboard from one org, see scorecards, funnels, workbench drill-downs, AI PR views, artifact and epic analytics, template drift, data-quality warnings, and adoption highlights, with no writes to GitHub and no tokens in output.
