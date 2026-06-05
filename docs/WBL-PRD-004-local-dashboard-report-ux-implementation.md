# WBL-PRD-004 implementation notes

## Scope shipped

Workbench Lens now supports the local dashboard/report UX from WBL-PRD-004:

- `fetch` runs the read-only inventory → PR attribution → analytics pipeline.
- `build` consumes generated JSON and writes a static dashboard bundle.
- `preview` serves that bundle from a local HTTP server.
- The dashboard renders action-required findings, overview scorecards, lifecycle funnel counts, workbench drill-downs, known/suspected AI PR views, artifacts/epics, template health, data quality, and adoption highlights.

## Dashboard data contract

`workbench_lens.dashboard.create_dashboard_data()` builds a sanitized JSON model with two precomputed windows:

- `last_90_days` uses `default_window_days` from config.
- `all_time` uses the full generated JSON input.

The browser toggle switches between those precomputed windows in memory. The dashboard JavaScript does not use `fetch()` and contains no GitHub API URL.

## Static bundle contents

`workbench_lens.dashboard.build_dashboard_bundle()` writes:

```text
site/workbench-lens/
├── index.html
└── assets/
    ├── dashboard-data.json
    ├── dashboard.js
    └── styles.css
```

The HTML embeds the generated data for offline/file rendering and the JSON asset is included for exportability. The bundle is local-only and gitignored under `site/` because it can contain confidential org metadata.

## Safety and privacy

The dashboard reducer recursively redacts high-confidence GitHub token values and omits these fields from the bundle:

- `raw_snapshots`
- `api_usage`
- artifact `content`
- PR `body_excerpt`
- PR `author`
- commit author/message excerpts

No individual contributor leaderboard or ranking data is emitted. AI PR views keep `known_ai` and `suspected_ai` separate and preserve classification reasons.

## Accessibility

The dashboard uses native radios, selects, links, tables, and `<details>` blocks for keyboard usability. Statuses include text labels (`Warning`, `Clean`, `Behind`, `Error`) alongside visual styling, so color is not the only signal.

## Test coverage

`tests/test_wbl_prd_004.py` covers:

- static bundle generation from JSON without GitHub client creation;
- overview scorecards and stale scan warning;
- separate known/suspected AI PR rows with reasons;
- lifecycle funnel counts, including execution-started and code-merged evidence;
- template drift and ledger drift drill-down evidence;
- 90-day/all-time toggle from precomputed data without refetch;
- token scan over generated bundle;
- omission of raw snapshots, body excerpts, private PR authors, and leaderboards;
- keyboard-friendly controls/tables and textual status labels.
