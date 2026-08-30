"""Build DWD, DWS, and ADS from the synchronized YMatrix ODS layer."""

from __future__ import annotations

import sys

import psycopg
from psycopg import sql

from data_sync.common import (
    TABLES,
    DemoError,
    Settings,
    connect_target,
    qualified_table,
)
from warehouse.common import WAREHOUSE_SQL_PATHS, execute_sql_file


def table_count(
    connection: psycopg.Connection, schema_name: str, table_name: str
) -> int:
    query = sql.SQL("SELECT COUNT(*) FROM {}").format(
        qualified_table(schema_name, table_name)
    )
    with connection.cursor() as cursor:
        cursor.execute(query)
        return cursor.fetchone()[0]


def check_ods_ready(
    connection: psycopg.Connection, settings: Settings
) -> dict[str, int]:
    counts: dict[str, int] = {}
    try:
        for table in TABLES:
            counts[table.name] = table_count(
                connection, settings.schema, table.name
            )
    except psycopg.errors.UndefinedTable as error:
        raise DemoError(
            "ODS tables are missing. Run make sync before make warehouse."
        ) from error
    if counts["orders"] == 0 or counts["order_items"] == 0:
        raise DemoError(
            "ODS orders or order_items is empty. Run make sync with source data first."
        )
    return counts


def validate_build(
    connection: psycopg.Connection,
    settings: Settings,
    ods_counts: dict[str, int],
) -> dict[str, int]:
    counts = {
        "dwd.order_detail": table_count(
            connection, settings.dwd_schema, "order_detail"
        ),
        "dwd.order_item_detail": table_count(
            connection, settings.dwd_schema, "order_item_detail"
        ),
        "dws.daily_sales": table_count(
            connection, settings.dws_schema, "daily_sales"
        ),
        "ads.daily_sales": table_count(
            connection, settings.ads_schema, "daily_sales"
        ),
        "ads.product_sales_top10": table_count(
            connection, settings.ads_schema, "product_sales_top10"
        ),
        "ads.user_repeat_rate": table_count(
            connection, settings.ads_schema, "user_repeat_rate"
        ),
        "ads.category_sales_share": table_count(
            connection, settings.ads_schema, "category_sales_share"
        ),
    }
    if counts["dwd.order_detail"] != ods_counts["orders"]:
        raise DemoError("DWD order count does not match ODS orders.")
    if counts["dwd.order_item_detail"] != ods_counts["order_items"]:
        raise DemoError("DWD item count does not match ODS order_items.")
    if counts["dws.daily_sales"] == 0 or counts["ads.daily_sales"] == 0:
        raise DemoError("Daily sales is empty after warehouse processing.")
    if not 1 <= counts["ads.product_sales_top10"] <= 10:
        raise DemoError("Product Top 10 must contain between 1 and 10 rows.")
    if counts["ads.user_repeat_rate"] != 1:
        raise DemoError("User repeat-rate report must contain exactly one row.")
    if counts["ads.category_sales_share"] == 0:
        raise DemoError("Category sales-share report is empty.")
    return counts


def run_build(settings: Settings) -> None:
    with connect_target(settings) as target:
        try:
            ods_counts = check_ods_ready(target, settings)
            print(
                f"[OK] ODS is ready: orders={ods_counts['orders']}, "
                f"order_items={ods_counts['order_items']}"
            )

            for path in WAREHOUSE_SQL_PATHS:
                execute_sql_file(target, path, settings)
                print(f"[OK] Executed {path.name}")

            counts = validate_build(target, settings, ods_counts)
            target.commit()
        except Exception:
            target.rollback()
            raise

    for name, count in counts.items():
        print(f"[OK] {name}: {count} rows")
    print("[OK] DWD, DWS, and ADS committed atomically")


def main() -> int:
    try:
        run_build(Settings.load())
    except DemoError as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        print(f"[ERROR] YMatrix connection or SQL error: {error}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"[ERROR] Local configuration or SQL error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
