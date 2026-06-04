---
id: epic-WBL-EPIC-001
status: draft
title: Workbench Lens org dashboard
created: 2026-06-04
owner: amit-t
precision_mode: on
source_grill: docs/grills/2026-06-04-1622-workbench-lens-dashboard-deep.md
target_repo: workbench-lens
---

# EPIC-WBL-001: Workbench Lens org dashboard

## Problem

Amit needs one local dashboard that shows how deployed workbenches are used across a GitHub org. Today each workbench is inspected one repo at a time. That hides adoption blockers, template drift, artifact quality issues, and AI delivery evidence.

## Outcome

Workbench owners can find at least 3 actionable adoption or health blockers per month and cut manual workbench status reporting by 50% within 60 days of first internal use.

## Users and stakeholders

- Primary: Workbench owner, reviews org-wide workbench health weekly, owns ai-workbench template adoption.
- Secondary: Engineering manager, reviews team-level AI delivery signals without individual contributor ranking.
- Secondary: Developer and QA pair, uses drill-down views to fix one workbench's missing artifacts, stale template, or routing drift.
- Affected: Executive sponsor, consumes high-level trends, not raw contributor surveillance.

## Product slices

| PRD | Title | Purpose | Build order |
| --- | --- | --- | --- |
| WBL-PRD-001 | Workbench discovery and inventory | Find stamped workbench repos, verify identity, parse config, produce normalized inventory. | 1 |
| WBL-PRD-002 | AI PR attribution and delivery signals | Classify AI-authored PRs across workbench and registered code repos with confidence reasons. | 2 |
| WBL-PRD-003 | Artifact, epic, and health analytics | Turn ledgers, artifacts, PR evidence, and template versions into health metrics. | 3 |
| WBL-PRD-004 | Local dashboard and report UX | Render scorecards, funnels, tables, drill-downs, and data-quality warnings from precomputed JSON. | 4 |

## Decisions from grill

- First release decision-maker: workbench owner.
- Default scan scope: one configured GitHub org per run.
- Discovery contract: configured prefixes plus topic plus contents verification.
- Default prefixes: `wb-` and `workbench-`.
- Prefix config: config file defaults, environment override, CLI override.
- Runtime mode: local CLI fetch plus optional local preview server.
- Storage: normalized local JSON by default, raw snapshots only when debug is enabled.
- API style: REST for repo contents, GraphQL for PR and repo search where it reduces pagination.
- Writes: none in MVP.
- Tone: team and workbench aggregates, no individual leaderboards.

## Out of scope for MVP

- Jira API integration. Local evidence tiers stand in until Jira is explicitly configured later.
- Hosted scheduled scans. Manual refresh and last-fetched timestamp ship first.
- GitHub write-back actions, including issue creation, topic edits, labels, or comments.
- Billing or ROI calculations.
- Individual contributor rankings.

## Repo distribution note

The implementation repo will be named `workbench-lens`. Amit plans to keep it in both remotes. PRDs assume one codebase and one target repo name: `workbench-lens`.
