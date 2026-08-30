"""Preflight, initialize, or fully synchronize SQLite data into YMatrix."""

from __future__ import annotations

import argparse
import sqlite3
import sys

import psycopg
from psycopg import sql

from data_sync.common import (
    TABLES,
    DemoError,
    Settings,
    connect_source,
    connect_target,
    execute_ods_ddl,
    format_counts,
    iter_source_batches,
    qualified_table,
    source_counts,
    target_count,
    validate_source_schema,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check or synchronize the SQLite demo database into YMatrix."
    )
    parser.add_argument(
        "--mode",
        choices=("doctor", "init", "sync"),
        default="sync",
        help="doctor checks access, init creates empty ODS tables, sync reloads all data",
    )
    return parser.parse_args()


def check_target(settings: Settings) -> tuple[str, str, str, bool]:
    with connect_target(settings) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT current_database(),
                       current_user,
                       version(),
                       has_database_privilege(
                           current_user, current_database(), 'CREATE'
                       )
                """
            )
            database, user, version, can_create = cursor.fetchone()
    return database, user, version, can_create


def run_doctor(settings: Settings) -> None:
    print(f"[OK] Configuration loaded for {settings.target_label}")
    print(f"[OK] Target ODS schema: {settings.schema}")
    print(
        "[OK] Target warehouse schemas: "
        f"DWD={settings.dwd_schema}, DWS={settings.dws_schema}, "
        f"ADS={settings.ads_schema}"
    )

    if settings.sqlite_db_path.is_file():
        with connect_source(settings) as source:
            validate_source_schema(source)
            counts = source_counts(source)
        print(f"[OK] SQLite source: {settings.sqlite_db_path}")
        print(f"[OK] SQLite rows: {', '.join(format_counts(counts))}")
    else:
        print(
            f"[WARN] SQLite source does not exist yet: {settings.sqlite_db_path}. "
            "Run make generate before make sync."
        )

    database, user, version, can_create = check_target(settings)
    print(f"[OK] Connected to database: {database}")
    print(f"[OK] Authenticated as: {user}")
    print(f"[OK] Server version: {version.splitlines()[0]}")

    lowered_version = version.lower()
    if "matrixdb" not in lowered_version and "ymatrix" not in lowered_version:
        print(
            "[WARN] Server version does not explicitly identify itself as "
            "YMatrix/MatrixDB."
        )
    if not can_create:
        raise DemoError(
            f"User {user} lacks CREATE privilege on database {database}."
        )
    print("[OK] CREATE privilege is available")


def run_init(settings: Settings) -> None:
    with connect_target(settings) as target:
        execute_ods_ddl(target, settings)
        target.commit()
    print(f"[OK] ODS schema and five tables are ready in {settings.schema}")


def build_insert_query(settings: Settings, table) -> sql.Composed:
    columns = sql.SQL(", ").join(sql.Identifier(column) for column in table.columns)
    placeholders = sql.SQL(", ").join(
        sql.Placeholder() for _ in table.columns
    )
    return sql.SQL("INSERT INTO {table} ({columns}) VALUES ({values})").format(
        table=qualified_table(settings.schema, table.name),
        columns=columns,
        values=placeholders,
    )


def truncate_target(target: psycopg.Connection, settings: Settings) -> None:
    tables = sql.SQL(", ").join(
        qualified_table(settings.schema, table.name) for table in reversed(TABLES)
    )
    with target.cursor() as cursor:
        cursor.execute(sql.SQL("TRUNCATE TABLE {}").format(tables))


def run_sync(settings: Settings) -> None:
    with connect_source(settings) as source:
        validate_source_schema(source)
        expected_counts = source_counts(source)

        with connect_target(settings) as target:
            try:
                execute_ods_ddl(target, settings)
                truncate_target(target, settings)

                with target.cursor() as cursor:
                    for table in TABLES:
                        inserted = 0
                        query = build_insert_query(settings, table)
                        for batch in iter_source_batches(source, table):
                            cursor.executemany(query, batch)
                            inserted += len(batch)
                        print(f"[OK] Loaded {table.name}: {inserted} rows")

                actual_counts = {
                    table.name: target_count(target, settings.schema, table)
                    for table in TABLES
                }
                if actual_counts != expected_counts:
                    raise DemoError(
                        "Target counts differ before commit: "
                        f"source={expected_counts}, target={actual_counts}"
                    )
                target.commit()
            except Exception:
                target.rollback()
                raise

    print("[OK] Full synchronization committed atomically")
    print(f"[OK] Synchronized rows: {', '.join(format_counts(actual_counts))}")


def main() -> int:
    args = parse_args()
    try:
        settings = Settings.load()
        if args.mode == "doctor":
            run_doctor(settings)
        elif args.mode == "init":
            run_init(settings)
        else:
            run_sync(settings)
    except DemoError as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        print(f"[ERROR] YMatrix connection or SQL error: {error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"[ERROR] Local source error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
