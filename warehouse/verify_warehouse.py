"""Verify warehouse grains, reconciliations, and five ADS metrics."""

from __future__ import annotations

import sys
from decimal import Decimal

import psycopg

from data_sync.common import DemoError, Settings, connect_target
from warehouse.common import render_sql_template


ZERO = Decimal("0")
PERCENT_TOLERANCE = Decimal("0.01")


def scalar(
    connection: psycopg.Connection, settings: Settings, query: str
):
    rendered = render_sql_template(query, settings)
    with connection.cursor() as cursor:
        cursor.execute(rendered)
        return cursor.fetchone()[0]


def pair(
    connection: psycopg.Connection, settings: Settings, query: str
):
    rendered = render_sql_template(query, settings)
    with connection.cursor() as cursor:
        cursor.execute(rendered)
        return cursor.fetchone()


class Checks:
    def __init__(self) -> None:
        self.failures: list[str] = []

    def equal(self, name: str, actual, expected) -> None:
        if actual == expected:
            print(f"[OK] {name}: {actual}")
        else:
            print(f"[FAIL] {name}: actual={actual}, expected={expected}")
            self.failures.append(f"{name}: actual={actual}, expected={expected}")

    def true(self, name: str, condition: bool, details: str) -> None:
        if condition:
            print(f"[OK] {name}: {details}")
        else:
            print(f"[FAIL] {name}: {details}")
            self.failures.append(f"{name}: {details}")

    def finish(self) -> None:
        if self.failures:
            raise DemoError("Warehouse verification failed: " + "; ".join(self.failures))


def verify_grains(
    connection: psycopg.Connection, settings: Settings, checks: Checks
) -> None:
    ods_orders = scalar(
        connection, settings, "SELECT COUNT(*) FROM ${ODS_SCHEMA}.orders"
    )
    dwd_orders = scalar(
        connection, settings, "SELECT COUNT(*) FROM ${DWD_SCHEMA}.order_detail"
    )
    ods_items = scalar(
        connection, settings, "SELECT COUNT(*) FROM ${ODS_SCHEMA}.order_items"
    )
    dwd_items = scalar(
        connection,
        settings,
        "SELECT COUNT(*) FROM ${DWD_SCHEMA}.order_item_detail",
    )
    checks.equal("DWD order grain matches ODS", dwd_orders, ods_orders)
    checks.equal("DWD item grain matches ODS", dwd_items, ods_items)

    duplicate_orders = scalar(
        connection,
        settings,
        """
        SELECT COUNT(*) - COUNT(DISTINCT order_id)
        FROM ${DWD_SCHEMA}.order_detail
        """,
    )
    duplicate_items = scalar(
        connection,
        settings,
        """
        SELECT COUNT(*) - COUNT(DISTINCT order_item_id)
        FROM ${DWD_SCHEMA}.order_item_detail
        """,
    )
    checks.equal("DWD duplicate order IDs", duplicate_orders, 0)
    checks.equal("DWD duplicate order-item IDs", duplicate_items, 0)

    orphan_items = scalar(
        connection,
        settings,
        """
        SELECT COUNT(*)
        FROM ${DWD_SCHEMA}.order_item_detail i
        LEFT JOIN ${DWD_SCHEMA}.order_detail o ON o.order_id = i.order_id
        LEFT JOIN ${ODS_SCHEMA}.products p ON p.product_id = i.product_id
        WHERE o.order_id IS NULL OR p.product_id IS NULL
        """,
    )
    invalid_amounts = scalar(
        connection,
        settings,
        """
        SELECT COUNT(*)
        FROM ${DWD_SCHEMA}.order_item_detail
        WHERE gross_amount < 0
           OR discount_amount < 0
           OR discount_amount > gross_amount
           OR net_amount < 0
           OR net_amount <> gross_amount - discount_amount
        """,
    )
    payment_mismatches = scalar(
        connection,
        settings,
        """
        SELECT COUNT(*)
        FROM ${DWD_SCHEMA}.order_detail
        WHERE is_valid_order
          AND net_amount <> successful_paid_amount
        """,
    )
    checks.equal("DWD orphan relationships", orphan_items, 0)
    checks.equal("DWD invalid monetary rows", invalid_amounts, 0)
    checks.equal("Valid order/payment amount mismatches", payment_mismatches, 0)


def verify_summaries(
    connection: psycopg.Connection, settings: Settings, checks: Checks
) -> tuple[Decimal, int]:
    dwd_gmv, valid_orders = pair(
        connection,
        settings,
        """
        SELECT COALESCE(SUM(net_amount), 0), COUNT(*)
        FROM ${DWD_SCHEMA}.order_detail
        WHERE is_valid_order
        """,
    )
    dwd_item_gmv = scalar(
        connection,
        settings,
        """
        SELECT COALESCE(SUM(net_amount), 0)
        FROM ${DWD_SCHEMA}.order_item_detail
        WHERE is_valid_order
        """,
    )
    daily_gmv, daily_orders = pair(
        connection,
        settings,
        """
        SELECT COALESCE(SUM(daily_gmv), 0), COALESCE(SUM(paid_order_count), 0)
        FROM ${DWS_SCHEMA}.daily_sales
        """,
    )
    product_gmv = scalar(
        connection,
        settings,
        "SELECT COALESCE(SUM(product_gmv), 0) FROM ${DWS_SCHEMA}.product_sales",
    )
    category_gmv = scalar(
        connection,
        settings,
        "SELECT COALESCE(SUM(category_gmv), 0) FROM ${DWS_SCHEMA}.category_sales",
    )
    user_orders = scalar(
        connection,
        settings,
        """
        SELECT COALESCE(SUM(paid_order_count), 0)
        FROM ${DWS_SCHEMA}.user_purchase
        """,
    )

    checks.equal("DWD order and item GMV", dwd_item_gmv, dwd_gmv)
    checks.equal("DWS daily GMV", daily_gmv, dwd_gmv)
    checks.equal("DWS product GMV", product_gmv, dwd_gmv)
    checks.equal("DWS category GMV", category_gmv, dwd_gmv)
    checks.equal("DWS daily order count", daily_orders, valid_orders)
    checks.equal("DWS user order count", user_orders, valid_orders)
    return Decimal(dwd_gmv), valid_orders


def verify_ads(
    connection: psycopg.Connection,
    settings: Settings,
    checks: Checks,
    expected_gmv: Decimal,
    expected_orders: int,
) -> None:
    ads_gmv, ads_orders = pair(
        connection,
        settings,
        """
        SELECT COALESCE(SUM(daily_gmv), 0), COALESCE(SUM(daily_order_count), 0)
        FROM ${ADS_SCHEMA}.daily_sales
        """,
    )
    checks.equal("ADS daily GMV", ads_gmv, expected_gmv)
    checks.equal("ADS daily order count", ads_orders, expected_orders)

    top_count, top_integrity = pair(
        connection,
        settings,
        """
        SELECT
          COUNT(*),
          COUNT(*) = COUNT(DISTINCT sales_rank)
            AND COUNT(*) = COUNT(DISTINCT product_id)
            AND MIN(sales_rank) = 1
            AND MAX(sales_rank) = COUNT(*)
        FROM ${ADS_SCHEMA}.product_sales_top10
        """,
    )
    expected_top_count = min(
        10,
        scalar(
            connection,
            settings,
            "SELECT COUNT(*) FROM ${DWS_SCHEMA}.product_sales",
        ),
    )
    checks.equal("ADS Product Top 10 row count", top_count, expected_top_count)
    checks.true("ADS Product Top 10 ranks", bool(top_integrity), str(top_integrity))

    expected_buyers, expected_repeaters = pair(
        connection,
        settings,
        """
        SELECT
          COUNT(*),
          SUM(CASE WHEN paid_order_count >= 2 THEN 1 ELSE 0 END)
        FROM ${DWS_SCHEMA}.user_purchase
        """,
    )
    actual_buyers, actual_repeaters = pair(
        connection,
        settings,
        """
        SELECT purchasing_user_count, repeat_user_count
        FROM ${ADS_SCHEMA}.user_repeat_rate
        """,
    )
    repeat_rate = scalar(
        connection,
        settings,
        "SELECT repeat_rate_pct FROM ${ADS_SCHEMA}.user_repeat_rate",
    )
    expected_rate = (
        (Decimal(100) * Decimal(expected_repeaters) / Decimal(expected_buyers)).quantize(
            Decimal("0.0001")
        )
        if expected_buyers
        else ZERO
    )
    checks.equal("ADS purchasing users", actual_buyers, expected_buyers)
    checks.equal("ADS repeat users", actual_repeaters, expected_repeaters)
    checks.equal("ADS repeat rate", repeat_rate, expected_rate)
    checks.true(
        "ADS repeat-rate range",
        ZERO <= Decimal(repeat_rate) <= Decimal(100),
        f"{repeat_rate}%",
    )

    dws_categories = scalar(
        connection,
        settings,
        "SELECT COUNT(*) FROM ${DWS_SCHEMA}.category_sales",
    )
    ads_categories, category_share_total = pair(
        connection,
        settings,
        """
        SELECT COUNT(*), COALESCE(SUM(sales_share_pct), 0)
        FROM ${ADS_SCHEMA}.category_sales_share
        """,
    )
    checks.equal("ADS category row count", ads_categories, dws_categories)
    checks.true(
        "ADS category-share total",
        abs(Decimal(category_share_total) - Decimal(100)) <= PERCENT_TOLERANCE,
        f"{category_share_total}%",
    )


def run_verification(settings: Settings) -> None:
    checks = Checks()
    with connect_target(settings) as target:
        target.read_only = True
        verify_grains(target, settings, checks)
        dwd_gmv, valid_orders = verify_summaries(target, settings, checks)
        verify_ads(target, settings, checks, dwd_gmv, valid_orders)
    checks.finish()
    print("[OK] Warehouse layers and five business metrics are consistent")


def main() -> int:
    try:
        run_verification(Settings.load())
    except psycopg.errors.UndefinedTable as error:
        print(
            "[ERROR] Warehouse tables are missing. Run make warehouse first. "
            f"Details: {error}",
            file=sys.stderr,
        )
        return 1
    except DemoError as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        print(f"[ERROR] YMatrix connection or SQL error: {error}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"[ERROR] Local configuration error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
