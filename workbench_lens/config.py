"""Configuration loading for Workbench Lens.

Precedence is CLI > environment > config file > built-in defaults.
"""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

DEFAULT_REPO_PREFIXES = ["wb-", "workbench-"]
DEFAULT_CONFIG_PATH = Path("workbench-lens.config.json")
DEFAULT_OUTPUT_PATH = Path("data/workbenches.json")
DEFAULT_MODE = "local"
DEFAULT_RAW_SNAPSHOTS = False
DEFAULT_WRITE_ACTIONS = False


class ConfigError(ValueError):
    """Raised when configuration cannot be loaded safely."""


@dataclass(slots=True)
class EffectiveConfig:
    org: str | None
    repo_prefixes: list[str] = field(default_factory=lambda: list(DEFAULT_REPO_PREFIXES))
    output_path: Path = DEFAULT_OUTPUT_PATH
    mode: str = DEFAULT_MODE
    raw_snapshots: bool = DEFAULT_RAW_SNAPSHOTS
    write_actions: bool = DEFAULT_WRITE_ACTIONS
    config_path: Path | None = None
    sources: dict[str, str] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "org": self.org,
            "repo_prefixes": list(self.repo_prefixes),
            "output_path": str(self.output_path),
            "mode": self.mode,
            "raw_snapshots": self.raw_snapshots,
            "write_actions": self.write_actions,
            "config_path": str(self.config_path) if self.config_path else None,
            "sources": dict(self.sources),
        }


def load_config(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    config_path: str | Path | None = DEFAULT_CONFIG_PATH,
) -> EffectiveConfig:
    """Load effective config using CLI > env > config file > defaults.

    Passing ``config_path=None`` disables config file loading. CLI ``--config`` can
    still specify a config file explicitly.
    """

    env_map = dict(os.environ if env is None else env)
    args = _parse_args(argv)

    selected_config_path: Path | None
    if args.config:
        selected_config_path = Path(args.config)
    elif env_map.get("WORKBENCH_LENS_CONFIG"):
        selected_config_path = Path(env_map["WORKBENCH_LENS_CONFIG"])
    elif config_path is None:
        selected_config_path = None
    else:
        selected_config_path = Path(config_path)

    config_data: dict[str, Any] = {}
    config_source_path: Path | None = None
    if selected_config_path and selected_config_path.exists():
        config_source_path = selected_config_path
        config_data = _read_json_config(selected_config_path)

    sources: dict[str, str] = {}

    org, org_source = _first_non_empty(
        (args.org, "cli"),
        (env_map.get("WORKBENCH_LENS_ORG"), "env"),
        (_string_value(config_data.get("org")), "config"),
        (None, "default"),
    )
    sources["org"] = org_source

    config_prefixes = _prefixes_from_config(config_data, org)
    repo_prefixes, prefix_source = _first_prefixes(
        (_prefixes_from_cli(args.repo_prefix), "cli"),
        (_split_prefixes(env_map.get("WORKBENCH_LENS_REPO_PREFIXES")), "env"),
        (config_prefixes, "config"),
        (list(DEFAULT_REPO_PREFIXES), "default"),
    )
    sources["repo_prefixes"] = prefix_source

    output_path, output_source = _first_non_empty(
        (args.output, "cli"),
        (env_map.get("WORKBENCH_LENS_OUTPUT"), "env"),
        (_string_value(config_data.get("output_path")), "config"),
        (str(DEFAULT_OUTPUT_PATH), "default"),
    )
    sources["output_path"] = output_source

    mode, mode_source = _first_non_empty(
        (args.mode, "cli"),
        (env_map.get("WORKBENCH_LENS_MODE"), "env"),
        (_string_value(config_data.get("mode")), "config"),
        (DEFAULT_MODE, "default"),
    )
    sources["mode"] = mode_source

    raw_snapshots, raw_source = _first_bool(
        (args.raw_snapshots, "cli"),
        (env_map.get("WORKBENCH_LENS_RAW_SNAPSHOTS"), "env"),
        (config_data.get("raw_snapshots"), "config"),
        (DEFAULT_RAW_SNAPSHOTS, "default"),
    )
    sources["raw_snapshots"] = raw_source

    write_actions, write_source = _first_bool(
        (args.write_actions, "cli"),
        (env_map.get("WORKBENCH_LENS_WRITE_ACTIONS"), "env"),
        (config_data.get("write_actions"), "config"),
        (DEFAULT_WRITE_ACTIONS, "default"),
    )
    sources["write_actions"] = write_source

    return EffectiveConfig(
        org=org,
        repo_prefixes=_normalize_prefixes(repo_prefixes),
        output_path=Path(output_path),
        mode=mode or DEFAULT_MODE,
        raw_snapshots=raw_snapshots,
        write_actions=write_actions,
        config_path=config_source_path,
        sources=sources,
    )


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="workbench-lens", add_help=True)
    parser.add_argument("--org", dest="org")
    parser.add_argument("--repo-prefix", dest="repo_prefix", action="append", default=[])
    parser.add_argument("--repo-prefixes", dest="repo_prefix", action="append")
    parser.add_argument("--config", dest="config")
    parser.add_argument("--output", dest="output")
    parser.add_argument("--mode", dest="mode")
    parser.add_argument("--raw-snapshots", dest="raw_snapshots", action="store_true", default=None)
    parser.add_argument("--no-raw-snapshots", dest="raw_snapshots", action="store_false")
    parser.add_argument("--write-actions", dest="write_actions", action="store_true", default=None)
    parser.add_argument("--no-write-actions", dest="write_actions", action="store_false")
    return parser.parse_args(list(argv) if argv is not None else None)


def _read_json_config(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"config file is not valid JSON: {path}: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"config file root must be an object: {path}")
    return data


def _prefixes_from_config(config_data: Mapping[str, Any], org: str | None) -> list[str] | None:
    if org:
        orgs = config_data.get("orgs")
        if isinstance(orgs, Mapping):
            org_config = orgs.get(org)
            if isinstance(org_config, Mapping):
                prefixes = _coerce_prefixes(org_config.get("repo_prefixes"))
                if prefixes:
                    return prefixes
    return _coerce_prefixes(config_data.get("repo_prefixes"))


def _prefixes_from_cli(values: Sequence[str] | None) -> list[str] | None:
    if not values:
        return None
    prefixes: list[str] = []
    for value in values:
        prefixes.extend(_split_prefixes(value) or [])
    return prefixes or None


def _split_prefixes(value: str | None) -> list[str] | None:
    if value is None:
        return None
    prefixes = [part.strip() for part in value.split(",") if part.strip()]
    return prefixes or None


def _coerce_prefixes(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return _split_prefixes(value)
    if isinstance(value, list):
        prefixes = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        return prefixes or None
    raise ConfigError("repo_prefixes must be a string or list of strings")


def _normalize_prefixes(prefixes: Sequence[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for prefix in prefixes:
        clean = prefix.strip()
        if not clean or clean in seen:
            continue
        seen.add(clean)
        result.append(clean)
    if not result:
        raise ConfigError("repo_prefixes cannot be empty")
    return result


def _string_value(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _first_non_empty(*candidates: tuple[str | None, str]) -> tuple[str | None, str]:
    for value, source in candidates:
        if value is not None and str(value).strip():
            return str(value).strip(), source
    return None, "default"


def _first_prefixes(*candidates: tuple[list[str] | None, str]) -> tuple[list[str], str]:
    for prefixes, source in candidates:
        if prefixes:
            return prefixes, source
    return list(DEFAULT_REPO_PREFIXES), "default"


def _first_bool(*candidates: tuple[Any, str]) -> tuple[bool, str]:
    for value, source in candidates:
        if value is None:
            continue
        return _coerce_bool(value), source
    return False, "default"


def _coerce_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
    raise ConfigError(f"expected boolean value, got {value!r}")
