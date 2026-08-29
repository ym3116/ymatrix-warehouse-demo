"""Verify that SQLite source data was reproduced in the YMatrix ODS layer."""

from __future__ import annotations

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
    qualified_table,
    source_counts,
    source_key_range,
    target_count,
    target_key_range,
    validate_source_schema,
)


def duplicate_id_count(
    target: psycopg.Connection, settings: Settings, table
) -> int:
    query = sql.SQL(
        "SELECT COUNT(*) - COUNT(DISTINCT {id}) FROM {table}"
    ).format(
        id=sql.Identifier(table.id_column),
        table=qualified_table(settings.schema, table.name),
    )
    with target.cursor() as cursor:
        cursor.execute(query)
        return cursor.fetchone()[0]


def orphan_checks(
    target: psycopg.Connection, settings: Settings
) -> dict[str, int]:
    schema = sql.Identifier(settings.schema)
    checks = {
        "orders_without_user": sql.SQL(
            "SELECT COUNT(*) FROM {s}.orders o "
            "LEFT JOIN {s}.users u ON u.user_id = o.user_id "
            "WHERE u.user_id IS NULL"
        ).format(s=schema),
        "items_without_order": sql.SQL(
            "SELECT COUNT(*) FROM {s}.order_items i "
            "LEFT JOIN {s}.orders o ON o.order_id = i.order_id "
            "WHERE o.order_id IS NULL"
        ).format(s=schema),
        "items_without_product": sql.SQL(
            "SELECT COUNT(*) FROM {s}.order_items i "
            "LEFT JOIN {s}.products p ON p.product_id = i.product_id "
            "WHERE p.product_id IS NULL"
        ).format(s=schema),
        "payments_without_order": sql.SQL(
            "SELECT COUNT(*) FROM {s}.payments p "
            "LEFT JOIN {s}.orders o ON o.order_id = p.order_id "
            "WHERE o.order_id IS NULL"
        ).format(s=schema),
    }
    results = {}
    with target.cursor() as cursor:
        for name, query in checks.items():
            cursor.execute(query)
            results[name] = cursor.fetchone()[0]
    return results


def run_verification(settings: Settings) -> None:
    failures: list[str] = []
    with connect_source(settings) as source, connect_target(settings) as target:
        validate_source_schema(source)
        expected_counts = source_counts(source)

        for table in TABLES:
            source_count = expected_counts[table.name]
            ymatrix_count = target_count(target, settings.schema, table)
            source_range = source_key_range(source, table)
            ymatrix_range = target_key_range(target, settings.schema, table)
            duplicate_count = duplicate_id_count(target, settings, table)

            status = "OK"
            if source_count != ymatrix_count:
                status = "FAIL"
                failures.append(
                    f"{table.name} count: SQLite={source_count}, YMatrix={ymatrix_count}"
                )
            if source_range != ymatrix_range:
                status = "FAIL"
                failures.append(
                    f"{table.name} key range: SQLite={source_range}, "
                    f"YMatrix={ymatrix_range}"
                )
            if duplicate_count:
                status = "FAIL"
                failures.append(
                    f"{table.name} contains {duplicate_count} duplicate IDs"
                )
            print(
                f"[{status}] {table.name}: rows={ymatrix_count}, "
                f"key_range={ymatrix_range}, duplicate_ids={duplicate_count}"
            )

        for name, count in orphan_checks(target, settings).items():
            status = "OK" if count == 0 else "FAIL"
            print(f"[{status}] {name}: {count}")
            if count:
                failures.append(f"{name}: {count}")

    if failures:
        details = "; ".join(failures)
        raise DemoError(f"Synchronization verification failed: {details}")
    print("[OK] SQLite and YMatrix counts, key ranges, and relationships match")


def main() -> int:
    try:
        run_verification(Settings.load())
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
