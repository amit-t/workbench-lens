---
id: WBL-PRD-001
title: Workbench discovery and inventory
status: draft
created: 2026-06-04
owner: amit-t
epic: WBL-EPIC-001
epic_context_path: docs/EPIC-WBL-001-workbench-lens.md
scope: service
target_repos: [workbench-lens]
precision_mode: on
source_grill: docs/grills/2026-06-04-1622-workbench-lens-dashboard-deep.md
sequence: 1
---

# WBL-PRD-001: Workbench discovery and inventory

## 1. Problem

Workbench Lens needs a trusted inventory before it can report usage. `init.wb` currently tags stamped repos with topic `ai-workbench`, writes `project.conf`, and stamps `.workbench-state/template-version.json`. Future workbench repos may use `workbench-` instead of `wb-`, so discovery cannot hardcode one prefix.

## 2. Goal

Find stamped workbench repos in one configured GitHub org with fewer than 2% false positives and produce a normalized inventory JSON that downstream PRDs can consume.

## 3. Users and stakeholders

- Primary: Workbench owner, runs a local scan for one org and checks which workbenches exist.
- Secondary: Engineering manager, filters inventory by owner, repo prefix, template version, and active status.
- Affected: Developer and QA pair, sees their workbench included only when it is truly stamped from `init.wb` or a compatible migration.

## 4. Scope

### In scope

- One GitHub org per run.
- Read-only GitHub access through `GITHUB_TOKEN`, `gh auth token`, or later GitHub App token plumbing.
- Candidate repo discovery from org repo listing or search.
- Prefix filtering with default prefixes `wb-` and `workbench-`.
- Prefix configuration from config file, environment override, and CLI override.
- Topic check for `ai-workbench`.
- Contents verification for `.workbench-manifest.json`, `project.conf`, and `.workbench-state/template-version.json` when present.
- `project.conf` parsing for label, repo URL, registered code repos, repo roles, graphified flag, and graphify mode when present.
- Normalized inventory JSON for workbench repos and registered code repos.
- Data-quality findings for missing topic, missing template version, missing or unparsable config, archived repo, and prefix mismatch.

### Out of scope

- Multi-org comparison in one run. Users run one org at a time.
- Full cloning every candidate repo.
- Running workbench commands inside remote repos.
- GitHub write actions, including adding missing topics.
- Jira lookup or epic status reconciliation.

## 5. Functional requirements

### FR-1: Configuration loading

Workbench Lens reads config in this precedence order:

1. CLI flags, for example `--org` and `--repo-prefix`.
2. Environment variables, for example `WORKBENCH_LENS_ORG` and `WORKBENCH_LENS_REPO_PREFIXES`.
3. Project config file, for example `workbench-lens.config.json`.
4. Built-in defaults.

Built-in default repo prefixes are `wb-` and `workbench-`. Config supports per-org prefix lists.

### FR-2: Candidate discovery

For the configured org, Lens fetches repo names, topics, archive state, default branch, visibility, created timestamp, pushed timestamp, and owner data. It keeps candidates that match at least one configured prefix or carry topic `ai-workbench`.

### FR-3: Stamped identity verification

For each candidate, Lens fetches known files through GitHub contents APIs:

- `.workbench-manifest.json`
- `project.conf`
- `.workbench-state/template-version.json`
- `.workbench-state/approved.json`
- `.workbench-state/published.json`

A repo is classified as:

| Classification | Rule |
| --- | --- |
| `verified_workbench` | Prefix or topic match plus `project.conf` and `.workbench-manifest.json`. |
| `probable_workbench` | Prefix or topic match plus either `project.conf` or `.workbench-manifest.json`. |
| `candidate_only` | Prefix or topic match without contents proof. |
| `rejected_candidate` | Prefix or topic match but contents contradict workbench shape. |

### FR-4: `project.conf` parsing

Lens parses only stable fields it needs. It must not execute `project.conf` as shell code. Parse failures create a data-quality finding instead of aborting the org scan.

Minimum parsed fields:

- Workbench label.
- Workbench repository URL.
- Template upstream URL if present.
- `REPOS` entries with name, URL, role, stack, and graphified flag.
- `GRAPHIFY_MODE` and `PRECISION_MODE` if present.

### FR-5: Inventory output

Lens writes `data/workbenches.json` with:

- `org`
- `fetched_at`
- `config_effective`
- `workbenches[]`
- `registered_repos[]`
- `findings[]`
- `api_usage`

Each finding includes `severity`, `workbench_repo`, `type`, `message`, and `evidence`.

## 6. Acceptance criteria

- [ ] Given `WORKBENCH_LENS_ORG=Invenco-Cloud-Systems-ICS`, when the scan runs with defaults, then repos named with `wb-` or `workbench-` prefixes are considered candidates.
- [ ] Given a config file with `repo_prefixes: ["planning-"]`, when no env or CLI override is set, then only `planning-` plus topic-matched repos are considered candidates.
- [ ] Given `WORKBENCH_LENS_REPO_PREFIXES=wb-,workbench-,planning-`, when the scan runs, then the effective config records all three prefixes.
- [ ] Given CLI `--repo-prefix workbench-`, when env also sets `WORKBENCH_LENS_REPO_PREFIXES`, then CLI value wins and the output records the source as `cli`.
- [ ] Given a candidate with topic `ai-workbench`, `project.conf`, and `.workbench-manifest.json`, then it is classified as `verified_workbench`.
- [ ] Given a candidate missing `.workbench-state/template-version.json`, then the repo remains classified but gets finding `missing_template_version`.
- [ ] Given an unparsable `project.conf`, then the org scan continues and emits finding `project_conf_parse_failed`.
- [ ] Given an archived workbench repo, then inventory includes it with `archived: true` and excludes it from active-workbench counts by default.
- [ ] Given 500 org repos and 100 candidates in a fixture, then the scan completes without full cloning any repo.

## 7. Non-functional requirements

| Category | Requirement |
| --- | --- |
| Latency | Local scan completes in under 10 minutes for 1,000 org repos and 200 workbench candidates on a normal laptop, excluding GitHub rate-limit waits. |
| UI data freshness | Inventory JSON records `fetched_at` and effective config source for every scan. |
| Availability | No hosted availability target in MVP. Local CLI must exit with deterministic codes and not require network beyond GitHub. |
| Throughput | Supports 1,000 org repos, 200 workbench repos, and 1,000 registered code repo entries. |
| Security | Tokens never appear in logs, JSON output, errors, or dashboard HTML. |
| Data classification | Private repo names, PR metadata, and artifact metadata are treated as confidential org data. |
| Residency | Generated data stays on local filesystem unless user explicitly copies it. |
| Compliance | No regulated customer data is intentionally fetched. If artifacts contain such data, Lens handles it as private repo content and stores locally only. |

## 8. Dependencies

- GitHub org access through token with repo read scope for private repos.
- GitHub APIs for repo listing, topic metadata, and contents reads.
- Stable workbench files created by `init.wb`: `.workbench-manifest.json`, `project.conf`, `.workbench-state/template-version.json`.
- Compatible parser for current `project.conf.template` shape.

## 9. Rollout plan

| Stage | Cohort | Gate | Rollback |
| --- | --- | --- | --- |
| Alpha | Amit scans one org locally. | Inventory includes known current workbench repos and no obvious non-workbench repos. | Delete generated `data/` and use previous script version. |
| Beta | 2 to 3 teams scan their org workbenches. | False positives below 2%, parse-failure findings are understandable. | Disable prefix override or revert to topic-only discovery in config. |
| MVP | Shared internally as read-only CLI. | CI fixture tests pass and README documents token scope. | Pin older release tag. |

Default flags:

- `WORKBENCH_LENS_MODE=local`
- `WORKBENCH_LENS_RAW_SNAPSHOTS=false`
- `WORKBENCH_LENS_WRITE_ACTIONS=false`

## 10. Metrics

- Verified workbench count by prefix and topic state.
- Candidate false-positive rate from manual spot checks.
- `project.conf` parse success rate.
- Missing template version count.
- Scan duration and API requests per 100 repos.
- Active versus archived workbench count.

## 11. Done when

Done means the scan can run against a real org in read-only mode, produce normalized inventory JSON, classify workbench identity with evidence, parse registered repos without executing shell config, and pass fixture tests for prefix overrides, topic checks, missing files, archived repos, and parser failures.
