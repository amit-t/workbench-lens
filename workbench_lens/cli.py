"""Command line interface for Workbench Lens."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Sequence

from .config import ConfigError, load_config
from .github_client import GitHubError, GitHubRestClient
from .inventory import scan_inventory


def main(argv: Sequence[str] | None = None) -> int:
    try:
        config = load_config(argv=argv)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    if not config.org:
        print("configuration error: org is required (--org or WORKBENCH_LENS_ORG)", file=sys.stderr)
        return 2
    if config.write_actions:
        print("configuration error: write actions are out of scope for WBL-PRD-001", file=sys.stderr)
        return 2

    try:
        client = GitHubRestClient()
        inventory = scan_inventory(config, client)
        _write_json(config.output_path, inventory)
    except (GitHubError, OSError, ValueError) as exc:
        print(f"scan error: {exc}", file=sys.stderr)
        return 1

    print(f"wrote {config.output_path}")
    return 0


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main_entry() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    main_entry()
