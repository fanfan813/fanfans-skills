#!/usr/bin/env python3
"""Execute a validated read-only query from a dbhub.properties source."""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from dbhub_sources import load_sources, resolve_password
from sql_guard import validate_sql

AUDIT_LOG_FILENAME = "readonly-db-query.log"
AUDIT_LOG_MAX_BYTES = 5 * 1024 * 1024
AUDIT_LOG_BACKUP_COUNT = 5
AUDIT_SQL_MAX_LENGTH = 4000

SENSITIVE_SQL_LITERAL_RE = re.compile(
    r"(?i)(\b(?:mobile|phone|tel|ktp|nik|id_no|id_card|identity_no|bank_card|card_no|account_no)\b"
    r"\s*(?:=|like|in\s*\()\s*)'([^']{7,})'"
)


def mask_sensitive_sql(sql: str) -> str:
    """Mask obvious sensitive literals (e.g. mobile/KTP/card) and cap SQL length for audit logs."""

    def _mask_match(match: re.Match[str]) -> str:
        prefix = match.group(1)
        value = match.group(2)
        if len(value) <= 6:
            masked = "*" * len(value)
        else:
            masked = f"{value[:3]}****{value[-4:]}"
        return f"{prefix}'{masked}'"

    masked_sql = SENSITIVE_SQL_LITERAL_RE.sub(_mask_match, sql)
    if len(masked_sql) > AUDIT_SQL_MAX_LENGTH:
        return f"{masked_sql[:AUDIT_SQL_MAX_LENGTH]}...(truncated)"
    return masked_sql


def resolve_audit_log_path(dbhub_path: Path, log_dir_arg: str | None) -> Path | None:
    """Resolve audit log path relative to the project (dbhub_path), ignoring script symlinks."""

    raw_override = (
        log_dir_arg
        if log_dir_arg is not None
        else os.getenv("READONLY_DB_LOG_DIR", "")
    ).strip()
    if raw_override.lower() in {"off", "none", "false", "0"}:
        return None

    if raw_override:
        log_dir = Path(raw_override).expanduser()
        if not log_dir.is_absolute():
            log_dir = Path.cwd() / log_dir
    else:
        # Anchor to dbhub.properties' logical parent so symlinked skills still log under the current project.
        logical_dbhub = dbhub_path if dbhub_path.is_absolute() else (Path.cwd() / dbhub_path)
        log_dir = logical_dbhub.parent / "logs"

    return log_dir / AUDIT_LOG_FILENAME


def build_audit_logger(log_path: Path | None) -> logging.Logger | None:
    """Create a rotating file logger for query audit entries; never writes to stdout."""

    if log_path is None:
        return None
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        logger = logging.getLogger(f"readonly_db_audit.{log_path}")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        if not logger.handlers:
            handler = RotatingFileHandler(
                filename=str(log_path),
                maxBytes=AUDIT_LOG_MAX_BYTES,
                backupCount=AUDIT_LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter("%(message)s"))
            logger.addHandler(handler)
        return logger
    except Exception:  # noqa: BLE001
        return None


def write_audit_log(
    logger: logging.Logger | None,
    *,
    source_id: str,
    engine: str,
    database: str,
    mode: str,
    name: str,
    ok: bool,
    elapsed_ms: int,
    sql: str,
    row_count: int | None = None,
    error: str | None = None,
) -> None:
    """Append one JSON-line audit record without ever failing the main query flow."""

    if logger is None:
        return
    record: dict[str, Any] = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source_id": source_id,
        "engine": engine,
        "database": database,
        "mode": mode,
        "name": name,
        "ok": ok,
        "elapsed_ms": elapsed_ms,
        "row_count": row_count,
        "sql": mask_sensitive_sql(sql),
    }
    if error:
        record["error"] = error
    try:
        logger.info(json.dumps(record, ensure_ascii=False))
    except Exception:  # noqa: BLE001
        pass


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI parser."""

    parser = argparse.ArgumentParser(description="Run a read-only SQL query.")
    parser.add_argument("--dbhub-path", required=True, help="Path to dbhub.properties")
    parser.add_argument(
        "--source-id",
        required=True,
        help="Source id in dbhub.properties, for example `test`",
    )
    query_group = parser.add_mutually_exclusive_group(required=True)
    query_group.add_argument("--sql", help="Single read-only SQL statement")
    query_group.add_argument(
        "--sql-file",
        help="Path to a JSON file containing a list of read-only SQL strings (or {name, sql} objects) to run over one connection",
    )
    query_group.add_argument("--describe", help="Describe a table or view name")
    parser.add_argument(
        "--schema",
        help="Optional schema name for --describe, mainly used by PostgreSQL",
    )
    parser.add_argument(
        "--format",
        choices=("json", "pretty"),
        default="json",
        help="Output format",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=200,
        help="Fail if result row count exceeds this value",
    )
    parser.add_argument(
        "--log-dir",
        default=None,
        help="Directory for audit log file (default: <dbhub_dir>/logs; set to 'off' to disable)",
    )
    return parser


def find_source(path: Path, source_id: str) -> dict[str, Any]:
    """Load and return the matching source config."""

    for source in load_sources(path):
        if str(source.get("id", "")) == source_id:
            return source
    raise ValueError(f"Source id not found: {source_id}")


def validate_inputs(sql: str, max_rows: int) -> str:
    """Validate user inputs and return normalized SQL."""

    if max_rows <= 0:
        raise ValueError("--max-rows must be positive.")

    result = validate_sql(sql)
    if not result.ok:
        raise ValueError(result.reason)
    return result.normalized_sql


def validate_identifier(name: str, arg_name: str) -> str:
    """Validate a simple SQL identifier."""

    if not name:
        raise ValueError(f"{arg_name} must not be empty.")
    if not all(char.isalnum() or char == "_" for char in name):
        raise ValueError(f"{arg_name} contains unsupported characters: {name}")
    return name


def build_describe_sql(
    source: dict[str, Any],
    describe_target: str,
    schema: str | None,
) -> str:
    """Build engine-specific SQL for table structure inspection."""

    engine = str(source.get("engine", "")).lower()
    table_name = validate_identifier(describe_target, "--describe")

    if engine in {"mysql", "mariadb"}:
        return f"DESCRIBE `{table_name}`"

    if engine in {"postgres", "postgresql"}:
        schema_name = validate_identifier(schema or "public", "--schema")
        return (
            "SELECT column_name, data_type, is_nullable, column_default "
            "FROM information_schema.columns "
            f"WHERE table_schema = '{schema_name}' "
            f"AND table_name = '{table_name}' "
            "ORDER BY ordinal_position"
        )

    raise ValueError(f"Unsupported database engine: {engine or 'unknown'}")


def mysql_connect(source: dict[str, Any], timeout_seconds: int) -> Any:
    """Create a MySQL connection using PyMySQL."""

    try:
        import pymysql
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "PyMySQL is required for MySQL sources but is not installed."
        ) from exc

    conn = pymysql.connect(
        host=str(source.get("host") or "localhost"),
        port=int(source.get("port") or 3306),
        user=str(source.get("username") or "") or None,
        password=resolve_password(source) or None,
        database=str(source.get("database") or "") or None,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=timeout_seconds,
        read_timeout=timeout_seconds,
        write_timeout=timeout_seconds,
        autocommit=True,
    )
    # Best-effort server-side read-only and query timeout guards; ignore on engines like Doris.
    timeout_ms = max(1, int(timeout_seconds) * 1000)
    with conn.cursor() as cursor:
        for guard_sql in (
            "SET SESSION TRANSACTION READ ONLY",
            f"SET SESSION max_execution_time = {timeout_ms}",
        ):
            try:
                cursor.execute(guard_sql)
            except Exception:  # noqa: BLE001
                pass
    return conn


def postgres_connect(source: dict[str, Any], timeout_seconds: int) -> Any:
    """Create a PostgreSQL connection using psycopg."""

    try:
        import psycopg
        from psycopg.rows import dict_row
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "psycopg is required for PostgreSQL sources but is not installed."
        ) from exc

    conn = psycopg.connect(
        host=str(source.get("host") or "localhost"),
        port=int(source.get("port") or 5432),
        user=str(source.get("username") or "") or None,
        password=resolve_password(source) or None,
        dbname=str(source.get("database") or "") or None,
        connect_timeout=timeout_seconds,
        autocommit=True,
        row_factory=dict_row,
    )
    # Force read-only at the session level to reduce risk from driver misuse.
    conn.execute("SET default_transaction_read_only = on")
    return conn


def connect(source: dict[str, Any]) -> Any:
    """Create a connection from a dbhub source definition."""

    engine = str(source.get("engine", "")).lower()
    timeout_seconds = int(source.get("connection_timeout") or 60)

    if engine in {"mysql", "mariadb"}:
        return mysql_connect(source, timeout_seconds)
    if engine in {"postgres", "postgresql"}:
        return postgres_connect(source, timeout_seconds)
    raise ValueError(f"Unsupported database engine: {engine or 'unknown'}")


def execute_query(
    connection: Any,
    sql: str,
    max_rows: int,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Execute SQL and return rows."""

    with connection.cursor() as cursor:
        cursor.execute(sql)
        rows = list(cursor.fetchall())

    if len(rows) > max_rows:
        raise ValueError(
            f"Query returned {len(rows)} rows, exceeding --max-rows={max_rows}."
        )

    if not rows:
        return [], []

    if isinstance(rows[0], dict):
        columns = list(rows[0].keys())
        return columns, rows

    raise RuntimeError("Database driver must return dict-like rows.")


def render_pretty(columns: list[str], rows: list[dict[str, Any]]) -> str:
    """Render a small human-readable table."""

    if not rows:
        return "(0 rows)"

    widths = {column: len(column) for column in columns}
    for row in rows:
        for column in columns:
            widths[column] = max(widths[column], len(str(row.get(column, ""))))

    header = " | ".join(column.ljust(widths[column]) for column in columns)
    separator = "-+-".join("-" * widths[column] for column in columns)
    body = [
        " | ".join(str(row.get(column, "")).ljust(widths[column]) for column in columns)
        for row in rows
    ]
    return "\n".join([header, separator, *body, f"({len(rows)} rows)"])


def load_sql_file(sql_file_path: Path, max_rows: int) -> list[tuple[str, str]]:
    """Load and validate a JSON list of read-only SQL queries."""

    raw_data = json.loads(sql_file_path.read_text(encoding="utf-8"))
    if not isinstance(raw_data, list) or not raw_data:
        raise ValueError("--sql-file must contain a non-empty JSON list.")

    validated_queries: list[tuple[str, str]] = []
    for index, item in enumerate(raw_data):
        if isinstance(item, str):
            name = f"q{index + 1}"
            raw_sql = item
        elif isinstance(item, dict) and isinstance(item.get("sql"), str):
            name = str(item.get("name") or f"q{index + 1}")
            raw_sql = item["sql"]
        else:
            raise ValueError(
                f"Invalid query entry at index {index}: expected string or {{name, sql}}."
            )
        validated_queries.append((name, validate_inputs(raw_sql, max_rows)))
    return validated_queries


def main() -> int:
    """CLI entry point."""

    args = build_parser().parse_args()
    dbhub_path = Path(args.dbhub_path)
    audit_logger = build_audit_logger(resolve_audit_log_path(dbhub_path, args.log_dir))
    mode = "sql_file" if args.sql_file else ("sql" if args.sql else "describe")
    engine = ""
    database = ""
    current_name = "describe" if args.describe else "q1"
    current_sql = args.sql or (f"DESCRIBE {args.describe}" if args.describe else str(args.sql_file or ""))
    overall_started_at = time.monotonic()

    try:
        source = find_source(dbhub_path, args.source_id)
        engine = str(source.get("engine") or "")
        database = str(source.get("database") or "")
        if args.sql_file:
            queries = load_sql_file(Path(args.sql_file), args.max_rows)
            connection = connect(source)
            try:
                results: list[dict[str, Any]] = []
                for name, normalized_sql in queries:
                    started_at = time.monotonic()
                    try:
                        columns, rows = execute_query(connection, normalized_sql, args.max_rows)
                        elapsed_ms = int((time.monotonic() - started_at) * 1000)
                        write_audit_log(
                            audit_logger,
                            source_id=args.source_id,
                            engine=engine,
                            database=database,
                            mode=mode,
                            name=name,
                            ok=True,
                            elapsed_ms=elapsed_ms,
                            sql=normalized_sql,
                            row_count=len(rows),
                        )
                        results.append(
                            {
                                "name": name,
                                "ok": True,
                                "elapsed_ms": elapsed_ms,
                                "sql": normalized_sql,
                                "row_count": len(rows),
                                "columns": columns,
                                "rows": rows,
                            }
                        )
                    except Exception as query_exc:  # noqa: BLE001
                        elapsed_ms = int((time.monotonic() - started_at) * 1000)
                        write_audit_log(
                            audit_logger,
                            source_id=args.source_id,
                            engine=engine,
                            database=database,
                            mode=mode,
                            name=name,
                            ok=False,
                            elapsed_ms=elapsed_ms,
                            sql=normalized_sql,
                            error=str(query_exc),
                        )
                        results.append(
                            {
                                "name": name,
                                "ok": False,
                                "elapsed_ms": elapsed_ms,
                                "sql": normalized_sql,
                                "error": str(query_exc),
                            }
                        )
            finally:
                connection.close()

            all_ok = all(bool(item.get("ok")) for item in results)
            if args.format == "pretty":
                blocks = []
                for item in results:
                    header = f"=== {item['name']} ({item['elapsed_ms']} ms) ==="
                    if item.get("ok"):
                        blocks.append(f"{header}\n{render_pretty(item['columns'], item['rows'])}")
                    else:
                        blocks.append(f"{header}\nERROR: {item.get('error')}")
                print("\n\n".join(blocks))
            else:
                print(
                    json.dumps(
                        {
                            "ok": all_ok,
                            "source_id": args.source_id,
                            "query_count": len(results),
                            "results": results,
                        },
                        ensure_ascii=False,
                        default=str,
                    )
                )
            return 0 if all_ok else 1

        raw_sql = args.sql or build_describe_sql(source, args.describe, args.schema)
        current_sql = raw_sql
        normalized_sql = validate_inputs(raw_sql, args.max_rows)
        current_sql = normalized_sql
        connection = connect(source)
        started_at = time.monotonic()
        try:
            columns, rows = execute_query(connection, normalized_sql, args.max_rows)
        finally:
            connection.close()
        elapsed_ms = int((time.monotonic() - started_at) * 1000)
        write_audit_log(
            audit_logger,
            source_id=args.source_id,
            engine=engine,
            database=database,
            mode=mode,
            name=current_name,
            ok=True,
            elapsed_ms=elapsed_ms,
            sql=normalized_sql,
            row_count=len(rows),
        )
    except Exception as exc:  # noqa: BLE001
        elapsed_ms = int((time.monotonic() - overall_started_at) * 1000)
        write_audit_log(
            audit_logger,
            source_id=args.source_id,
            engine=engine,
            database=database,
            mode=mode,
            name=current_name,
            ok=False,
            elapsed_ms=elapsed_ms,
            sql=current_sql,
            error=str(exc),
        )
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1

    payload = {
        "ok": True,
        "source_id": args.source_id,
        "elapsed_ms": elapsed_ms,
        "sql": normalized_sql,
        "row_count": len(rows),
        "columns": columns,
        "rows": rows,
    }

    if args.format == "pretty":
        print(render_pretty(columns, rows))
    else:
        print(json.dumps(payload, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
