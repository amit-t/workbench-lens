"""Command line interface for Workbench Lens."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Sequence

from .config import ConfigError, load_config
from .github_client import GitHubError, GitHubRestClient
from .analytics import scan_analytics
from .inventory import scan_inventory
from .pr_attribution import scan_pr_attribution


def main(argv: Sequence[str] | None = None) -> int:
    args = list(argv) if argv is not None else sys.argv[1:]
    command = "inventory"
    if args and args[0] in {"inventory", "prs", "analytics"}:
        command = args.pop(0)

    try:
        config = load_config(argv=args)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    if not config.org:
        print("configuration error: org is required (--org or WORKBENCH_LENS_ORG)", file=sys.stderr)
        return 2
    if config.write_actions:
        print("configuration error: write actions are out of scope for Workbench Lens local scans", file=sys.stderr)
        return 2

    try:
        if command == "prs":
            client = GitHubRestClient()
            inventory = _read_json(config.inventory_path)
            pr_output = scan_pr_attribution(config, client, inventory)
            _write_json(config.prs_output_path, pr_output)
            print(f"wrote {config.prs_output_path}")
            return 0
        if command == "analytics":
            inventory = _read_json(config.inventory_path)
            pr_outputs = _read_json(config.prs_output_path)
            client = None if isinstance(inventory.get("artifact_files"), list) else GitHubRestClient()
            analytics = scan_analytics(config, inventory, pr_outputs, client=client)
            _write_json(config.analytics_output_path, analytics)
            print(f"wrote {config.analytics_output_path}")
            return 0
        client = GitHubRestClient()
        inventory = scan_inventory(config, client)
        _write_json(config.output_path, inventory)
    except (GitHubError, OSError, ValueError) as exc:
        print(f"scan error: {exc}", file=sys.stderr)
        return 1

    print(f"wrote {config.output_path}")
    return 0


def _read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"inventory JSON root must be an object: {path}")
    return data


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main_entry() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    main_entry()
