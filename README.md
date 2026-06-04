# Workbench Lens PRD packet

Portable draft PRDs for the future `workbench-lens` repo.

## Files

| File | Purpose |
| --- | --- |
| `docs/EPIC-WBL-001-workbench-lens.md` | Epic context for the full dashboard product. |
| `docs/prds/WBL-PRD-001-workbench-discovery-inventory.md` | Repo discovery, prefix config, stamped workbench verification, inventory JSON. |
| `docs/prds/WBL-PRD-002-ai-pr-attribution-delivery-signals.md` | AI PR classification, confidence, delivery metrics. |
| `docs/prds/WBL-PRD-003-artifact-epic-health-analytics.md` | Artifact funnel, ledger drift, epic evidence tiers, template health. |
| `docs/prds/WBL-PRD-004-local-dashboard-report-ux.md` | Local fetch/build/preview dashboard and visual report UX. |

## Recommended build order

1. WBL-PRD-001.
2. WBL-PRD-002.
3. WBL-PRD-003.
4. WBL-PRD-004.

## Upload note

After `workbench-lens` exists, copy these files into that repo or into a planning workbench for `workbench-lens`. If using the workbench lifecycle, first create and approve the epic context, then publish and approve PRDs in order. Each PRD already declares `target_repos: [workbench-lens]`.

## Key decisions

- Discovery supports `wb-`, planned `workbench-`, and configured prefixes.
- Prefix config lives in project config, with environment and CLI overrides.
- MVP scans one GitHub org per run.
- MVP is read-only.
- MVP stores normalized local JSON by default.
- Known and suspected AI PRs stay separate.
- Dashboard defaults to workbench and team aggregates, not individual rankings.
