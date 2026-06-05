"""Safe parser for init.wb-style project.conf files.

This parser treats project.conf as data. It never invokes a shell, never sources
files, and never expands command substitutions.
"""

from __future__ import annotations

import json
import re
import shlex
from dataclasses import dataclass, field
from typing import Any

_ASSIGNMENT_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
_ARRAY_START_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\((.*)$")


class ProjectConfParseError(ValueError):
    """Raised when project.conf cannot be parsed as safe data."""


@dataclass(slots=True)
class RegisteredRepo:
    name: str
    url: str | None = None
    role: str | None = None
    stack: str | None = None
    graphified: bool | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "url": self.url,
            "role": self.role,
            "stack": self.stack,
            "graphified": self.graphified,
        }


@dataclass(slots=True)
class ParsedProjectConf:
    label: str | None = None
    workbench_repo_url: str | None = None
    template_upstream_url: str | None = None
    graphify_mode: str | None = None
    precision_mode: str | None = None
    repos: list[RegisteredRepo] = field(default_factory=list)
    raw_fields: dict[str, str] = field(default_factory=dict)


def parse_project_conf(text: str) -> ParsedProjectConf:
    """Parse stable Workbench fields from ``project.conf`` without execution."""

    fields: dict[str, str] = {}
    arrays: dict[str, list[str]] = {}
    lines = text.splitlines()
    index = 0

    while index < len(lines):
        raw_line = lines[index]
        line = _strip_comment(raw_line).strip()
        index += 1
        if not line:
            continue

        array_match = _ARRAY_START_RE.match(line)
        if array_match:
            key = array_match.group(1)
            rest = array_match.group(2)
            body_parts: list[str] = []
            done = False
            while True:
                maybe_body, done = _consume_array_fragment(rest)
                body_parts.append(maybe_body)
                if done:
                    break
                if index >= len(lines):
                    raise ProjectConfParseError(f"unterminated array assignment for {key}")
                rest = _strip_comment(lines[index]).strip()
                index += 1
            body = "\n".join(part for part in body_parts if part)
            arrays[key] = _split_shell_words(body)
            continue

        assignment_match = _ASSIGNMENT_RE.match(line)
        if assignment_match:
            key = assignment_match.group(1)
            value = assignment_match.group(2).strip()
            if value.startswith("("):
                raise ProjectConfParseError(f"malformed array assignment for {key}")
            fields[key] = _parse_scalar(value)
            continue

        raise ProjectConfParseError(f"unsupported project.conf line: {raw_line.strip()!r}")

    repos = _parse_repos(fields.get("REPOS"), arrays.get("REPOS"))
    return ParsedProjectConf(
        label=_first_field(fields, "WORKBENCH_LABEL", "LABEL", "PROJECT_LABEL"),
        workbench_repo_url=_first_field(fields, "WORKBENCH_REPO", "WORKBENCH_REPO_URL", "REPO_URL"),
        template_upstream_url=_first_field(fields, "TEMPLATE_UPSTREAM", "TEMPLATE_UPSTREAM_URL"),
        graphify_mode=_first_field(fields, "GRAPHIFY_MODE"),
        precision_mode=_first_field(fields, "PRECISION_MODE"),
        repos=repos,
        raw_fields=dict(fields),
    )


def _strip_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    result: list[str] = []
    for char in line:
        if escaped:
            result.append(char)
            escaped = False
            continue
        if char == "\\" and not in_single:
            result.append(char)
            escaped = True
            continue
        if char == "'" and not in_double:
            in_single = not in_single
            result.append(char)
            continue
        if char == '"' and not in_single:
            in_double = not in_double
            result.append(char)
            continue
        if char == "#" and not in_single and not in_double:
            break
        result.append(char)
    return "".join(result)


def _consume_array_fragment(fragment: str) -> tuple[str, bool]:
    in_single = False
    in_double = False
    escaped = False
    result: list[str] = []
    for char in fragment:
        if escaped:
            result.append(char)
            escaped = False
            continue
        if char == "\\" and not in_single:
            result.append(char)
            escaped = True
            continue
        if char == "'" and not in_double:
            in_single = not in_single
            result.append(char)
            continue
        if char == '"' and not in_single:
            in_double = not in_double
            result.append(char)
            continue
        if char == ")" and not in_single and not in_double:
            tail = "".join(result).strip()
            return tail, True
        result.append(char)
    return "".join(result), False


def _parse_scalar(value: str) -> str:
    if value == "":
        return ""
    words = _split_shell_words(value)
    if len(words) != 1:
        raise ProjectConfParseError(f"expected one scalar value, got {len(words)}")
    return words[0]


def _split_shell_words(value: str) -> list[str]:
    lexer = shlex.shlex(value, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        return list(lexer)
    except ValueError as exc:
        raise ProjectConfParseError(str(exc)) from exc


def _first_field(fields: dict[str, str], *names: str) -> str | None:
    for name in names:
        value = fields.get(name)
        if value is not None and value != "":
            return value
    return None


def _parse_repos(scalar_value: str | None, array_values: list[str] | None) -> list[RegisteredRepo]:
    entries: list[Any] = []
    if array_values:
        entries.extend(array_values)
    if scalar_value:
        stripped = scalar_value.strip()
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ProjectConfParseError(f"REPOS JSON parse failed: {exc.msg}") from exc
            if not isinstance(parsed, list):
                raise ProjectConfParseError("REPOS JSON must be a list")
            entries.extend(parsed)
        else:
            entries.extend(part.strip() for part in stripped.split(";") if part.strip())

    repos: list[RegisteredRepo] = []
    for entry in entries:
        repos.append(_parse_repo_entry(entry))
    return repos


def _parse_repo_entry(entry: Any) -> RegisteredRepo:
    if isinstance(entry, dict):
        name = _require_str(entry.get("name"), "repo name")
        return RegisteredRepo(
            name=name,
            url=_optional_str(entry.get("url")),
            role=_optional_str(entry.get("role")),
            stack=_optional_str(entry.get("stack")),
            graphified=_optional_bool(entry.get("graphified")),
        )
    if not isinstance(entry, str):
        raise ProjectConfParseError(f"unsupported REPOS entry type: {type(entry).__name__}")

    entry = entry.strip()
    if not entry:
        raise ProjectConfParseError("empty REPOS entry")
    if entry.startswith("{"):
        try:
            parsed = json.loads(entry)
        except json.JSONDecodeError as exc:
            raise ProjectConfParseError(f"REPOS object parse failed: {exc.msg}") from exc
        return _parse_repo_entry(parsed)

    if "|" in entry:
        parts = [part.strip() for part in entry.split("|")]
    elif "," in entry:
        parts = [part.strip() for part in entry.split(",")]
    elif "=" in entry:
        tokens = _split_shell_words(entry)
        values: dict[str, str] = {}
        for token in tokens:
            if "=" not in token:
                raise ProjectConfParseError(f"malformed REPOS token: {token!r}")
            key, value = token.split("=", 1)
            values[key.strip()] = value.strip()
        return RegisteredRepo(
            name=_require_str(values.get("name"), "repo name"),
            url=_optional_str(values.get("url")),
            role=_optional_str(values.get("role")),
            stack=_optional_str(values.get("stack")),
            graphified=_optional_bool(values.get("graphified")),
        )
    else:
        raise ProjectConfParseError(f"unsupported REPOS entry format: {entry!r}")

    if len(parts) < 2:
        raise ProjectConfParseError(f"REPOS entry needs at least name and url: {entry!r}")
    padded = parts + [None] * (5 - len(parts))
    return RegisteredRepo(
        name=_require_str(padded[0], "repo name"),
        url=_optional_str(padded[1]),
        role=_optional_str(padded[2]),
        stack=_optional_str(padded[3]),
        graphified=_optional_bool(padded[4]),
    )


def _require_str(value: Any, label: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ProjectConfParseError(f"missing {label}")


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    return str(value)


def _optional_bool(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on", "graphified"}:
            return True
        if normalized in {"0", "false", "no", "off", "not_graphified"}:
            return False
    raise ProjectConfParseError(f"invalid boolean value: {value!r}")
