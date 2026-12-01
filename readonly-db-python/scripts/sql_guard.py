#!/usr/bin/env python3
"""Validate that a SQL statement is strictly read-only."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path


FORBIDDEN_KEYWORDS = {
    "alter",
    "analyze",
    "attach",
    "call",
    "comment",
    "commit",
    "copy",
    "create",
    "deallocate",
    "delete",
    "detach",
    "do",
    "drop",
    "execute",
    "grant",
    "insert",
    "load",
    "lock",
    "merge",
    "prepare",
    "put",
    "refresh",
    "replace",
    "reset",
    "revoke",
    "rollback",
    "set",
    "truncate",
    "unload",
    "update",
    "upsert",
    "use",
    "vacuum",
}

ALLOWED_START = (
    "select",
    "show",
    "describe",
    "desc",
    "explain",
    "with",
)


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of SQL validation."""

    ok: bool
    reason: str
    normalized_sql: str


def strip_sql_comments(sql: str) -> str:
    """Remove line and block comments from SQL text."""

    without_line = re.sub(r"--.*?$", "", sql, flags=re.MULTILINE)
    return re.sub(r"/\*.*?\*/", "", without_line, flags=re.DOTALL)


def normalize_sql(sql: str) -> str:
    """Normalize SQL for validation."""

    collapsed = re.sub(r"\s+", " ", strip_sql_comments(sql)).strip()
    return collapsed.rstrip(";").strip()


def first_keyword(sql: str) -> str:
    """Return the first SQL keyword."""

    match = re.match(r"([a-zA-Z_]+)", sql)
    return match.group(1).lower() if match else ""


def has_multiple_statements(original_sql: str) -> bool:
    """Reject obvious multi-statement SQL."""

    parts = [part.strip() for part in original_sql.split(";") if part.strip()]
    return len(parts) > 1


def strip_string_literals(sql: str) -> str:
    """Replace single-quoted string literals with placeholders before keyword scan."""

    return re.sub(r"'(?:''|\\'|[^'])*'", "''", sql)


def is_safe_show_create(normalized: str) -> bool:
    """Allow `SHOW CREATE TABLE <name>` and `SHOW CREATE VIEW <name>`."""

    return bool(
        re.match(
            r"^show\s+create\s+(?:table|view)\s+[`\"a-zA-Z0-9_.]+$",
            normalized,
            flags=re.IGNORECASE,
        )
    )


def validate_sql(sql: str) -> ValidationResult:
    """Validate that SQL is read-only."""

    if not sql or not sql.strip():
        return ValidationResult(False, "SQL is empty.", "")

    if has_multiple_statements(sql):
        return ValidationResult(False, "Multiple SQL statements are not allowed.", "")

    normalized = normalize_sql(sql)
    keyword = first_keyword(normalized)

    if keyword not in ALLOWED_START:
        return ValidationResult(
            False,
            f"Statement must start with one of {ALLOWED_START}, got {keyword or 'unknown'}.",
            normalized,
        )

    if is_safe_show_create(normalized):
        return ValidationResult(True, "SQL is read-only.", normalized)

    scrubbed_sql = f" {strip_string_literals(normalized).lower()} "
    for forbidden in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{re.escape(forbidden)}\b", scrubbed_sql):
            return ValidationResult(
                False,
                f"Forbidden keyword detected: {forbidden}.",
                normalized,
            )

    return ValidationResult(True, "SQL is read-only.", normalized)


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI parser."""

    parser = argparse.ArgumentParser(description="Validate read-only SQL.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--sql", help="SQL text to validate")
    group.add_argument(
        "--sql-file",
        help="Path to a JSON file containing a list of SQL strings or {name, sql} objects",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="json",
        help="Output format",
    )
    return parser


def validate_sql_file(path: Path) -> list[dict[str, object]]:
    """Validate every query entry in a JSON batch file."""

    raw_data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw_data, list) or not raw_data:
        raise ValueError("--sql-file must contain a non-empty JSON list.")

    results: list[dict[str, object]] = []
    for index, item in enumerate(raw_data):
        if isinstance(item, str):
            name = f"q{index + 1}"
            sql = item
        elif isinstance(item, dict) and isinstance(item.get("sql"), str):
            name = str(item.get("name") or f"q{index + 1}")
            sql = item["sql"]
        else:
            raise ValueError(
                f"Invalid query entry at index {index}: expected string or {{name, sql}}."
            )
        checked = validate_sql(sql)
        results.append(
            {
                "name": name,
                "ok": checked.ok,
                "reason": checked.reason,
                "normalized_sql": checked.normalized_sql,
            }
        )
    return results


def main() -> int:
    """CLI entry point."""

    args = build_parser().parse_args()
    if args.sql_file:
        try:
            items = validate_sql_file(Path(args.sql_file))
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"ok": False, "reason": str(exc)}, ensure_ascii=False))
            return 1
        all_ok = all(bool(item["ok"]) for item in items)
        if args.format == "json":
            print(json.dumps({"ok": all_ok, "results": items}, ensure_ascii=False))
        else:
            for item in items:
                status = "OK" if item["ok"] else "BLOCKED"
                print(f"[{item['name']}] {status}: {item['reason']}")
        return 0 if all_ok else 1

    result = validate_sql(args.sql)

    if args.format == "json":
        print(
            json.dumps(
                {
                    "ok": result.ok,
                    "reason": result.reason,
                    "normalized_sql": result.normalized_sql,
                },
                ensure_ascii=False,
            )
        )
    else:
        status = "OK" if result.ok else "BLOCKED"
        print(f"{status}: {result.reason}")
        if result.normalized_sql:
            print(result.normalized_sql)

    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
