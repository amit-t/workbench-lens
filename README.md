# Workbench Lens

Read-only local CLI for discovering stamped AI workbench repositories in one GitHub org and writing a normalized inventory to `data/workbenches.json`.

This repository currently implements **WBL-PRD-001: Workbench discovery and inventory**. Later PRDs for PR attribution, health analytics, and dashboard UX are intentionally not implemented here.

## What WBL-PRD-001 does

- Lists repositories in one configured GitHub org.
- Keeps candidates whose names match configured prefixes or whose topics include `ai-workbench`.
- Default prefixes: `wb-`, `workbench-`.
- Verifies candidate identity by reading these files through GitHub contents APIs:
  - `.workbench-manifest.json`
  - `project.conf`
  - `.workbench-state/template-version.json`
  - `.workbench-state/approved.json`
  - `.workbench-state/published.json`
- Parses stable `project.conf` fields without executing shell code.
- Emits `data/workbenches.json` with workbench rows, registered code repo rows, data-quality findings, summary counts, and API usage.

## Requirements

- Python 3.11+
- GitHub read access to the org being scanned
- Either:
  - `GITHUB_TOKEN` / `GH_TOKEN`, or
  - authenticated GitHub CLI (`gh auth login`), used only to retrieve a token locally

### Token scope

Use the narrowest read-only token that can list target org repositories and read repository contents:

- Private org repos: GitHub fine-grained token with read-only access to repository metadata and contents for the selected org/repos, or classic token with appropriate `repo` read access.
- Public-only scans: public repository read access is enough.

Tokens are never written to `data/workbenches.json`, never printed by the CLI, and never intentionally included in errors.

## Configuration precedence

Workbench Lens loads config in this order:

1. CLI flags
2. Environment variables
3. `workbench-lens.config.json`
4. Built-in defaults

Supported inputs:

| Setting | CLI | Environment | Config key | Default |
| --- | --- | --- | --- | --- |
| Org | `--org` | `WORKBENCH_LENS_ORG` | `org` | required |
| Prefixes | `--repo-prefix wb- --repo-prefix workbench-` | `WORKBENCH_LENS_REPO_PREFIXES=wb-,workbench-` | `repo_prefixes` | `wb-`, `workbench-` |
| Output | `--output data/workbenches.json` | `WORKBENCH_LENS_OUTPUT` | `output_path` | `data/workbenches.json` |
| Mode | `--mode local` | `WORKBENCH_LENS_MODE` | `mode` | `local` |
| Raw snapshots | `--raw-snapshots` / `--no-raw-snapshots` | `WORKBENCH_LENS_RAW_SNAPSHOTS` | `raw_snapshots` | `false` |
| Write actions | not allowed for PRD-001 | `WORKBENCH_LENS_WRITE_ACTIONS` | `write_actions` | `false` |

Per-org prefix config is supported:

```json
{
  "org": "Invenco-Cloud-Systems-ICS",
  "orgs": {
    "Invenco-Cloud-Systems-ICS": {
      "repo_prefixes": ["wb-", "workbench-"]
    },
    "AnotherOrg": {
      "repo_prefixes": ["planning-"]
    }
  }
}
```

## Commands

Run with defaults plus env org:

```zsh
export WORKBENCH_LENS_ORG=Invenco-Cloud-Systems-ICS
python3 -m workbench_lens
```

Run with explicit CLI overrides:

```zsh
python3 -m workbench_lens \
  --org Invenco-Cloud-Systems-ICS \
  --repo-prefix wb- \
  --repo-prefix workbench- \
  --output data/workbenches.json
```

Run tests:

```zsh
python3 -m unittest discover -s tests -v
python3 -m compileall workbench_lens tests
```

`data/` is gitignored because inventory output can contain confidential org repository names and metadata.

## Output shape

`data/workbenches.json` contains:

```json
{
  "org": "Invenco-Cloud-Systems-ICS",
  "fetched_at": "2026-06-05T00:00:00Z",
  "config_effective": {
    "org": "Invenco-Cloud-Systems-ICS",
    "repo_prefixes": ["wb-", "workbench-"],
    "sources": {
      "org": "env",
      "repo_prefixes": "default"
    }
  },
  "summary": {
    "candidate_count": 0,
    "workbench_count": 0,
    "active_workbench_count": 0,
    "archived_workbench_count": 0,
    "registered_repo_count": 0
  },
  "workbenches": [],
  "registered_repos": [],
  "findings": [],
  "api_usage": {
    "repo_list_requests": 0,
    "contents_requests": 0,
    "contents_missing": 0,
    "contents_errors": 0
  }
}
```

Workbench classifications:

| Classification | Meaning |
| --- | --- |
| `verified_workbench` | Candidate has both `project.conf` and a valid `.workbench-manifest.json`. |
| `probable_workbench` | Candidate has either `project.conf` or a valid `.workbench-manifest.json`. |
| `candidate_only` | Candidate matched by prefix/topic but has no contents proof. |
| `rejected_candidate` | Candidate has contents that contradict the expected workbench shape, such as an invalid manifest without other proof. |

Data-quality findings include `missing_topic`, `prefix_mismatch`, `missing_manifest`, `missing_project_conf`, `missing_template_version`, `project_conf_parse_failed`, `manifest_parse_failed`, and `archived_repo`.
