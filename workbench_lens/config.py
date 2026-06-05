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
DEFAULT_INVENTORY_PATH = DEFAULT_OUTPUT_PATH
DEFAULT_PRS_OUTPUT_PATH = Path("data/prs.json")
DEFAULT_ANALYTICS_OUTPUT_PATH = Path("data/analytics.json")
DEFAULT_DASHBOARD_OUTPUT_PATH = Path("site/workbench-lens")
DEFAULT_MODE = "local"
DEFAULT_RAW_SNAPSHOTS = False
DEFAULT_WRITE_ACTIONS = False
DEFAULT_PR_WINDOW_DAYS = 90
DEFAULT_PR_ALL_TIME = False
DEFAULT_DASHBOARD_WINDOW_DAYS = 90
DEFAULT_STALE_SCAN_HOURS = 24
DEFAULT_PREVIEW_HOST = "127.0.0.1"
DEFAULT_PREVIEW_PORT = 8765
DEFAULT_STALE_DRAFT_DAYS = 14
DEFAULT_PUBLISHED_WAITING_DAYS = 7
DEFAULT_AI_ALIASES = [
    "ralph",
    "ralph-tui",
    "claude",
    "claude-code",
    "devin",
    "codex",
    "openai-codex",
]
DEFAULT_NON_PEOPLE = [
    "github-actions",
    "github-actions[bot]",
    "dependabot",
    "dependabot[bot]",
    "renovate",
    "renovate[bot]",
]
DEFAULT_MARKER_PATTERNS = {
    "body": [
        r"\bralph(?:-tui)?\b",
        r"\bclaude(?:\s+code)?\b",
        r"\bdevin\b",
        r"\bcodex\b",
        r"generated\s+by\s+(?:ralph|claude|devin|codex)",
    ],
    "branch": [
        r"^(?:ralph|claude|devin|codex)(?:/|-)",
        r"(?:^|/)(?:ralph|claude|devin|codex)(?:/|-)",
    ],
    "title": [
        r"\b(?:ralph|claude|devin|codex)\b",
    ],
    "commit_message": [
        r"\bralph(?:-tui)?\b",
        r"\bclaude(?:\s+code)?\b",
        r"\bdevin\b",
        r"\bcodex\b",
        r"co-authored-by:.*(?:ralph|claude|devin|codex)",
    ],
}
MARKER_PATTERN_FIELDS = ("body", "branch", "title", "commit_message")


class ConfigError(ValueError):
    """Raised when configuration cannot be loaded safely."""


@dataclass(slots=True)
class EffectiveConfig:
    org: str | None
    repo_prefixes: list[str] = field(default_factory=lambda: list(DEFAULT_REPO_PREFIXES))
    output_path: Path = DEFAULT_OUTPUT_PATH
    inventory_path: Path = DEFAULT_INVENTORY_PATH
    prs_output_path: Path = DEFAULT_PRS_OUTPUT_PATH
    analytics_output_path: Path = DEFAULT_ANALYTICS_OUTPUT_PATH
    dashboard_output_path: Path = DEFAULT_DASHBOARD_OUTPUT_PATH
    mode: str = DEFAULT_MODE
    raw_snapshots: bool = DEFAULT_RAW_SNAPSHOTS
    write_actions: bool = DEFAULT_WRITE_ACTIONS
    pr_window_days: int = DEFAULT_PR_WINDOW_DAYS
    pr_all_time: bool = DEFAULT_PR_ALL_TIME
    default_window_days: int = DEFAULT_DASHBOARD_WINDOW_DAYS
    stale_scan_hours: int = DEFAULT_STALE_SCAN_HOURS
    preview_host: str = DEFAULT_PREVIEW_HOST
    preview_port: int = DEFAULT_PREVIEW_PORT
    stale_draft_days: int = DEFAULT_STALE_DRAFT_DAYS
    published_waiting_days: int = DEFAULT_PUBLISHED_WAITING_DAYS
    latest_template_version: str | None = None
    ai_aliases: list[str] = field(default_factory=lambda: list(DEFAULT_AI_ALIASES))
    non_people: list[str] = field(default_factory=lambda: list(DEFAULT_NON_PEOPLE))
    marker_patterns: dict[str, list[str]] = field(default_factory=lambda: _copy_marker_patterns(DEFAULT_MARKER_PATTERNS))
    config_path: Path | None = None
    sources: dict[str, str] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "org": self.org,
            "repo_prefixes": list(self.repo_prefixes),
            "output_path": str(self.output_path),
            "inventory_path": str(self.inventory_path),
            "prs_output_path": str(self.prs_output_path),
            "analytics_output_path": str(self.analytics_output_path),
            "dashboard_output_path": str(self.dashboard_output_path),
            "mode": self.mode,
            "raw_snapshots": self.raw_snapshots,
            "write_actions": self.write_actions,
            "pr_window_days": self.pr_window_days,
            "pr_all_time": self.pr_all_time,
            "default_window_days": self.default_window_days,
            "stale_scan_hours": self.stale_scan_hours,
            "preview_host": self.preview_host,
            "preview_port": self.preview_port,
            "stale_draft_days": self.stale_draft_days,
            "published_waiting_days": self.published_waiting_days,
            "latest_template_version": self.latest_template_version,
            "ai_aliases": list(self.ai_aliases),
            "non_people": list(self.non_people),
            "marker_patterns": _copy_marker_patterns(self.marker_patterns),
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

    inventory_path, inventory_source = _first_non_empty(
        (args.inventory_path, "cli"),
        (env_map.get("WORKBENCH_LENS_INVENTORY"), "env"),
        (_string_value(config_data.get("inventory_path")), "config"),
        (str(DEFAULT_INVENTORY_PATH), "default"),
    )
    sources["inventory_path"] = inventory_source

    prs_output_path, prs_output_source = _first_non_empty(
        (args.prs_output, "cli"),
        (env_map.get("WORKBENCH_LENS_PRS_OUTPUT"), "env"),
        (_string_value(config_data.get("prs_output_path")), "config"),
        (str(DEFAULT_PRS_OUTPUT_PATH), "default"),
    )
    sources["prs_output_path"] = prs_output_source

    analytics_output_path, analytics_output_source = _first_non_empty(
        (args.analytics_output, "cli"),
        (env_map.get("WORKBENCH_LENS_ANALYTICS_OUTPUT"), "env"),
        (_string_value(config_data.get("analytics_output_path")), "config"),
        (str(DEFAULT_ANALYTICS_OUTPUT_PATH), "default"),
    )
    sources["analytics_output_path"] = analytics_output_source

    dashboard_output_path, dashboard_output_source = _first_non_empty(
        (args.dashboard_output, "cli"),
        (env_map.get("WORKBENCH_LENS_DASHBOARD_OUTPUT"), "env"),
        (_string_value(config_data.get("dashboard_output_path")), "config"),
        (str(DEFAULT_DASHBOARD_OUTPUT_PATH), "default"),
    )
    sources["dashboard_output_path"] = dashboard_output_source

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

    pr_window_days, pr_window_source = _first_int(
        (args.pr_window_days, "cli"),
        (env_map.get("WORKBENCH_LENS_PR_WINDOW_DAYS"), "env"),
        (config_data.get("pr_window_days"), "config"),
        (DEFAULT_PR_WINDOW_DAYS, "default"),
    )
    if pr_window_days <= 0:
        raise ConfigError("pr_window_days must be greater than zero")
    sources["pr_window_days"] = pr_window_source

    pr_all_time, pr_all_time_source = _first_bool(
        (args.pr_all_time, "cli"),
        (env_map.get("WORKBENCH_LENS_ALL_TIME"), "env"),
        (config_data.get("pr_all_time"), "config"),
        (DEFAULT_PR_ALL_TIME, "default"),
    )
    sources["pr_all_time"] = pr_all_time_source

    default_window_days, default_window_source = _first_int(
        (args.default_window_days, "cli"),
        (env_map.get("WORKBENCH_LENS_DEFAULT_WINDOW_DAYS"), "env"),
        (config_data.get("default_window_days"), "config"),
        (DEFAULT_DASHBOARD_WINDOW_DAYS, "default"),
    )
    if default_window_days <= 0:
        raise ConfigError("default_window_days must be greater than zero")
    sources["default_window_days"] = default_window_source

    stale_scan_hours, stale_scan_source = _first_int(
        (args.stale_scan_hours, "cli"),
        (env_map.get("WORKBENCH_LENS_STALE_SCAN_HOURS"), "env"),
        (config_data.get("stale_scan_hours"), "config"),
        (DEFAULT_STALE_SCAN_HOURS, "default"),
    )
    if stale_scan_hours <= 0:
        raise ConfigError("stale_scan_hours must be greater than zero")
    sources["stale_scan_hours"] = stale_scan_source

    preview_host, preview_host_source = _first_non_empty(
        (args.preview_host, "cli"),
        (env_map.get("WORKBENCH_LENS_PREVIEW_HOST"), "env"),
        (_string_value(config_data.get("preview_host")), "config"),
        (DEFAULT_PREVIEW_HOST, "default"),
    )
    sources["preview_host"] = preview_host_source

    preview_port, preview_port_source = _first_int(
        (args.preview_port, "cli"),
        (env_map.get("WORKBENCH_LENS_PREVIEW_PORT"), "env"),
        (config_data.get("preview_port"), "config"),
        (DEFAULT_PREVIEW_PORT, "default"),
    )
    if preview_port <= 0:
        raise ConfigError("preview_port must be greater than zero")
    sources["preview_port"] = preview_port_source

    stale_draft_days, stale_draft_source = _first_int(
        (args.stale_draft_days, "cli"),
        (env_map.get("WORKBENCH_LENS_STALE_DRAFT_DAYS"), "env"),
        (config_data.get("stale_draft_days"), "config"),
        (DEFAULT_STALE_DRAFT_DAYS, "default"),
    )
    if stale_draft_days <= 0:
        raise ConfigError("stale_draft_days must be greater than zero")
    sources["stale_draft_days"] = stale_draft_source

    published_waiting_days, published_waiting_source = _first_int(
        (args.published_waiting_days, "cli"),
        (env_map.get("WORKBENCH_LENS_PUBLISHED_WAITING_DAYS"), "env"),
        (config_data.get("published_waiting_days"), "config"),
        (DEFAULT_PUBLISHED_WAITING_DAYS, "default"),
    )
    if published_waiting_days <= 0:
        raise ConfigError("published_waiting_days must be greater than zero")
    sources["published_waiting_days"] = published_waiting_source

    latest_template_version, latest_template_source = _first_non_empty(
        (args.latest_template_version, "cli"),
        (env_map.get("WORKBENCH_LENS_LATEST_TEMPLATE_VERSION"), "env"),
        (_string_value(config_data.get("latest_template_version")), "config"),
        (None, "default"),
    )
    sources["latest_template_version"] = latest_template_source

    ai_aliases, ai_alias_source = _first_string_list(
        (_string_list_from_cli(args.ai_alias), "cli"),
        (_split_list(env_map.get("WORKBENCH_LENS_AI_ALIASES")), "env"),
        (_coerce_string_list(config_data.get("ai_aliases"), "ai_aliases"), "config"),
        (list(DEFAULT_AI_ALIASES), "default"),
    )
    sources["ai_aliases"] = ai_alias_source

    non_people, non_people_source = _first_string_list(
        (_string_list_from_cli(args.non_person), "cli"),
        (_split_list(env_map.get("WORKBENCH_LENS_NON_PEOPLE")), "env"),
        (_coerce_string_list(config_data.get("non_people"), "non_people"), "config"),
        (list(DEFAULT_NON_PEOPLE), "default"),
    )
    sources["non_people"] = non_people_source

    marker_patterns, marker_patterns_source = _first_marker_patterns(
        (_marker_patterns_from_cli(args.marker_pattern), "cli"),
        (_marker_patterns_from_env(env_map.get("WORKBENCH_LENS_MARKER_PATTERNS")), "env"),
        (_coerce_marker_patterns(config_data.get("marker_patterns")), "config"),
        (_copy_marker_patterns(DEFAULT_MARKER_PATTERNS), "default"),
    )
    sources["marker_patterns"] = marker_patterns_source

    return EffectiveConfig(
        org=org,
        repo_prefixes=_normalize_prefixes(repo_prefixes),
        output_path=Path(output_path),
        inventory_path=Path(inventory_path),
        prs_output_path=Path(prs_output_path),
        analytics_output_path=Path(analytics_output_path),
        dashboard_output_path=Path(dashboard_output_path),
        mode=mode or DEFAULT_MODE,
        raw_snapshots=raw_snapshots,
        write_actions=write_actions,
        pr_window_days=pr_window_days,
        pr_all_time=pr_all_time,
        default_window_days=default_window_days,
        stale_scan_hours=stale_scan_hours,
        preview_host=preview_host or DEFAULT_PREVIEW_HOST,
        preview_port=preview_port,
        stale_draft_days=stale_draft_days,
        published_waiting_days=published_waiting_days,
        latest_template_version=latest_template_version,
        ai_aliases=_normalize_strings(ai_aliases),
        non_people=_normalize_strings(non_people),
        marker_patterns=marker_patterns,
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
    parser.add_argument("--inventory", dest="inventory_path")
    parser.add_argument("--prs-output", "--pr-output", dest="prs_output")
    parser.add_argument("--analytics-output", dest="analytics_output")
    parser.add_argument("--dashboard-output", dest="dashboard_output")
    parser.add_argument("--mode", dest="mode")
    parser.add_argument("--raw-snapshots", dest="raw_snapshots", action="store_true", default=None)
    parser.add_argument("--no-raw-snapshots", dest="raw_snapshots", action="store_false")
    parser.add_argument("--write-actions", dest="write_actions", action="store_true", default=None)
    parser.add_argument("--no-write-actions", dest="write_actions", action="store_false")
    parser.add_argument("--window-days", dest="pr_window_days")
    parser.add_argument("--all-time", dest="pr_all_time", action="store_true", default=None)
    parser.add_argument("--no-all-time", dest="pr_all_time", action="store_false")
    parser.add_argument("--default-window-days", dest="default_window_days")
    parser.add_argument("--stale-scan-hours", dest="stale_scan_hours")
    parser.add_argument("--host", "--preview-host", dest="preview_host")
    parser.add_argument("--port", "--preview-port", dest="preview_port")
    parser.add_argument("--stale-draft-days", dest="stale_draft_days")
    parser.add_argument("--published-waiting-days", dest="published_waiting_days")
    parser.add_argument("--latest-template-version", dest="latest_template_version")
    parser.add_argument("--ai-alias", "--ai-aliases", dest="ai_alias", action="append", default=[])
    parser.add_argument("--non-person", "--non-people", dest="non_person", action="append", default=[])
    parser.add_argument("--marker-pattern", dest="marker_pattern", action="append", default=[])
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


def _split_list(value: str | None) -> list[str] | None:
    if value is None:
        return None
    values = [part.strip() for part in value.split(",") if part.strip()]
    return values or None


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


def _normalize_strings(values: Sequence[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        clean = value.strip()
        key = clean.lower()
        if not clean or key in seen:
            continue
        seen.add(key)
        result.append(clean)
    return result


def _string_list_from_cli(values: Sequence[str] | None) -> list[str] | None:
    if not values:
        return None
    result: list[str] = []
    for value in values:
        result.extend(_split_list(value) or [])
    return result or None


def _coerce_string_list(value: Any, label: str) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return _split_list(value)
    if isinstance(value, list):
        result = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        return result
    raise ConfigError(f"{label} must be a string or list of strings")


def _copy_marker_patterns(patterns: Mapping[str, Sequence[str]]) -> dict[str, list[str]]:
    return {field: list(patterns.get(field, [])) for field in MARKER_PATTERN_FIELDS}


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


def _first_string_list(*candidates: tuple[list[str] | None, str]) -> tuple[list[str], str]:
    for values, source in candidates:
        if values is not None:
            return values, source
    return [], "default"


def _first_marker_patterns(*candidates: tuple[dict[str, list[str]] | None, str]) -> tuple[dict[str, list[str]], str]:
    for patterns, source in candidates:
        if patterns is not None:
            return patterns, source
    return _copy_marker_patterns(DEFAULT_MARKER_PATTERNS), "default"


def _first_bool(*candidates: tuple[Any, str]) -> tuple[bool, str]:
    for value, source in candidates:
        if value is None:
            continue
        return _coerce_bool(value), source
    return False, "default"


def _first_int(*candidates: tuple[Any, str]) -> tuple[int, str]:
    for value, source in candidates:
        if value is None:
            continue
        try:
            return int(value), source
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"expected integer value, got {value!r}") from exc
    return 0, "default"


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


def _marker_patterns_from_env(value: str | None) -> dict[str, list[str]] | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"marker_patterns env JSON is invalid: {exc.msg}") from exc
        return _coerce_marker_patterns(parsed)
    return _coerce_marker_patterns(_split_list(stripped))


def _marker_patterns_from_cli(values: Sequence[str] | None) -> dict[str, list[str]] | None:
    if not values:
        return None
    patterns = {field: [] for field in MARKER_PATTERN_FIELDS}
    for value in values:
        if "=" in value:
            field, pattern = value.split("=", 1)
            field = field.strip()
            pattern = pattern.strip()
            if field not in MARKER_PATTERN_FIELDS:
                raise ConfigError(f"marker pattern field must be one of {', '.join(MARKER_PATTERN_FIELDS)}")
            if pattern:
                patterns[field].append(pattern)
        else:
            pattern = value.strip()
            if pattern:
                patterns["body"].append(pattern)
    return patterns


def _coerce_marker_patterns(value: Any) -> dict[str, list[str]] | None:
    if value is None:
        return None
    patterns = {field: [] for field in MARKER_PATTERN_FIELDS}
    if isinstance(value, Mapping):
        for field, raw_patterns in value.items():
            if field not in MARKER_PATTERN_FIELDS:
                raise ConfigError(f"marker_patterns field must be one of {', '.join(MARKER_PATTERN_FIELDS)}")
            coerced = _coerce_string_list(raw_patterns, f"marker_patterns.{field}")
            patterns[field] = coerced or []
        return patterns
    if isinstance(value, list) or isinstance(value, str):
        coerced = _coerce_string_list(value, "marker_patterns")
        patterns["body"] = coerced or []
        return patterns
    raise ConfigError("marker_patterns must be an object, string, or list of strings")
