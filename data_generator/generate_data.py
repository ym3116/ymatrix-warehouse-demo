"""Build a deterministic SQLite e-commerce source database from scratch."""

from __future__ import annotations

import argparse
import os
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path


CATEGORIES = (
    "Electronics",
    "Home Appliances",
    "Apparel",
    "Books",
    "Beauty",
    "Toys",
)
CITIES = ("Shanghai", "Beijing", "Shenzhen", "Hangzhou", "Chengdu", "Nanjing")
PAYMENT_METHODS = ("ALIPAY", "WECHAT_PAY", "CARD")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a complete SQLite business database atomically."
    )
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--seed-data", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--users", type=int, default=300)
    parser.add_argument("--products", type=int, default=100)
    parser.add_argument("--orders", type=int, default=2000)
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--start-date", default="2026-06-01")
    args = parser.parse_args()
    if min(args.users, args.products, args.orders, args.days) <= 0:
        parser.error("--users, --products, --orders and --days must all be positive")
    if args.products < len(CATEGORIES):
        parser.error(f"--products must be at least {len(CATEGORIES)}")
    try:
        datetime.strptime(args.start_date, "%Y-%m-%d")
    except ValueError as error:
        parser.error(f"--start-date must use YYYY-MM-DD: {error}")
    return args


def timestamp(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


def next_id(connection: sqlite3.Connection, table: str, id_column: str) -> int:
    return connection.execute(
        f"SELECT COALESCE(MAX({id_column}), 0) + 1 FROM {table}"
    ).fetchone()[0]


def build_users(
    rng: random.Random, count: int, start_date: datetime, user_id_start: int
):
    rows = []
    for offset in range(count):
        user_id = user_id_start + offset
        registered_at = start_date - timedelta(
            days=rng.randint(1, 365), seconds=rng.randint(0, 86_399)
        )
        rows.append(
            (
                user_id,
                f"Generated User {offset + 1:04d}",
                f"generated.user.{user_id}@example.com",
                rng.choice(CITIES),
                "ACTIVE" if rng.random() < 0.95 else "INACTIVE",
                timestamp(registered_at),
                timestamp(registered_at),
            )
        )
    return rows


def build_products(
    rng: random.Random, count: int, start_date: datetime, product_id_start: int
):
    rows = []
    for offset in range(count):
        product_id = product_id_start + offset
        category = CATEGORIES[offset % len(CATEGORIES)]
        list_price_cents = rng.randint(1_000, 150_000)
        created_at = start_date - timedelta(days=rng.randint(30, 365))
        rows.append(
            (
                product_id,
                f"{category} Product {offset + 1:03d}",
                category,
                list_price_cents / 100,
                "ACTIVE" if rng.random() < 0.97 else "INACTIVE",
                timestamp(created_at),
                timestamp(created_at),
            )
        )
    return rows


def choose_order_status(rng: random.Random) -> str:
    roll = rng.random()
    if roll < 0.72:
        return "PAID"
    if roll < 0.84:
        return "CANCELLED"
    if roll < 0.90:
        return "PENDING"
    return "REFUNDED"


def build_transactions(
    rng: random.Random,
    user_rows,
    product_rows,
    order_count: int,
    start_date: datetime,
    days: int,
    order_id_start: int,
    order_item_id_start: int,
    payment_id_start: int,
):
    orders = []
    order_items = []
    payments = []
    item_id = order_item_id_start
    payment_id = payment_id_start
    product_by_id = {row[0]: row for row in product_rows}
    product_ids = list(product_by_id)
    user_ids = [row[0] for row in user_rows]

    for offset in range(order_count):
        order_id = order_id_start + offset
        user_id = rng.choice(user_ids)
        status = choose_order_status(rng)
        ordered_at = start_date + timedelta(
            days=rng.randrange(days), seconds=rng.randrange(86_400)
        )
        updated_at = ordered_at + timedelta(minutes=rng.randint(1, 120))
        orders.append(
            (
                order_id,
                user_id,
                status,
                "CNY",
                timestamp(ordered_at),
                timestamp(updated_at),
            )
        )

        selected_products = rng.sample(
            product_ids, k=rng.randint(1, min(4, len(product_ids)))
        )
        order_total_cents = 0
        for product_id in selected_products:
            quantity = rng.randint(1, 3)
            list_price_cents = round(product_by_id[product_id][3] * 100)
            price_percent = rng.choice((90, 95, 100, 100))
            unit_price_cents = round(list_price_cents * price_percent / 100)
            gross_cents = unit_price_cents * quantity
            discount_percent = rng.choice((0, 0, 5, 10))
            discount_cents = round(gross_cents * discount_percent / 100)
            order_total_cents += gross_cents - discount_cents
            order_items.append(
                (
                    item_id,
                    order_id,
                    product_id,
                    quantity,
                    unit_price_cents / 100,
                    discount_cents / 100,
                    timestamp(ordered_at),
                )
            )
            item_id += 1

        order_total = order_total_cents / 100
        method = rng.choice(PAYMENT_METHODS)
        if status == "PAID":
            if rng.random() < 0.15:
                failed_at = ordered_at + timedelta(minutes=2)
                payments.append(
                    (
                        payment_id,
                        order_id,
                        "FAILED",
                        method,
                        order_total,
                        None,
                        None,
                        timestamp(failed_at),
                        timestamp(failed_at),
                    )
                )
                payment_id += 1
            paid_at = ordered_at + timedelta(minutes=rng.randint(3, 30))
            payments.append(
                (
                    payment_id,
                    order_id,
                    "SUCCESS",
                    method,
                    order_total,
                    f"TXN-GEN-{order_id}",
                    timestamp(paid_at),
                    timestamp(ordered_at + timedelta(minutes=1)),
                    timestamp(paid_at),
                )
            )
            payment_id += 1
        elif status == "REFUNDED":
            paid_at = ordered_at + timedelta(minutes=rng.randint(3, 30))
            refund_at = paid_at + timedelta(hours=rng.randint(1, 72))
            payments.append(
                (
                    payment_id,
                    order_id,
                    "REFUNDED",
                    method,
                    order_total,
                    f"TXN-GEN-{order_id}",
                    timestamp(paid_at),
                    timestamp(ordered_at + timedelta(minutes=1)),
                    timestamp(refund_at),
                )
            )
            payment_id += 1
        elif status == "PENDING":
            created_at = ordered_at + timedelta(minutes=1)
            payments.append(
                (
                    payment_id,
                    order_id,
                    "PENDING",
                    method,
                    order_total,
                    None,
                    None,
                    timestamp(created_at),
                    timestamp(created_at),
                )
            )
            payment_id += 1
        elif rng.random() < 0.6:
            failed_at = ordered_at + timedelta(minutes=2)
            payments.append(
                (
                    payment_id,
                    order_id,
                    "FAILED",
                    method,
                    order_total,
                    None,
                    None,
                    timestamp(failed_at),
                    timestamp(failed_at),
                )
            )
            payment_id += 1

    return orders, order_items, payments


def insert_generated_rows(connection: sqlite3.Connection, args: argparse.Namespace):
    rng = random.Random(args.seed)
    start_date = datetime.strptime(args.start_date, "%Y-%m-%d")
    user_id_start = next_id(connection, "users", "user_id")
    product_id_start = next_id(connection, "products", "product_id")
    order_id_start = next_id(connection, "orders", "order_id")
    order_item_id_start = next_id(connection, "order_items", "order_item_id")
    payment_id_start = next_id(connection, "payments", "payment_id")

    users = build_users(rng, args.users, start_date, user_id_start)
    products = build_products(rng, args.products, start_date, product_id_start)
    orders, order_items, payments = build_transactions(
        rng,
        users,
        products,
        args.orders,
        start_date,
        args.days,
        order_id_start,
        order_item_id_start,
        payment_id_start,
    )

    connection.executemany(
        """
        INSERT INTO users
          (user_id, full_name, email, city, user_status, registered_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        users,
    )
    connection.executemany(
        """
        INSERT INTO products
          (product_id, product_name, category_name, list_price, product_status,
           created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        products,
    )
    connection.executemany(
        """
        INSERT INTO orders
          (order_id, user_id, order_status, currency, ordered_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        orders,
    )
    connection.executemany(
        """
        INSERT INTO order_items
          (order_item_id, order_id, product_id, quantity, unit_price,
           discount_amount, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        order_items,
    )
    connection.executemany(
        """
        INSERT INTO payments
          (payment_id, order_id, payment_status, payment_method, paid_amount,
           transaction_ref, paid_at, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        payments,
    )
    return {
        "users": len(users),
        "products": len(products),
        "orders": len(orders),
        "order_items": len(order_items),
        "payments": len(payments),
    }


def validate_continuous_ids(connection: sqlite3.Connection) -> None:
    id_columns = (
        ("users", "user_id"),
        ("products", "product_id"),
        ("orders", "order_id"),
        ("order_items", "order_item_id"),
        ("payments", "payment_id"),
    )
    for table, id_column in id_columns:
        minimum, maximum, count = connection.execute(
            f"SELECT MIN({id_column}), MAX({id_column}), COUNT(*) FROM {table}"
        ).fetchone()
        if count and (minimum != 1 or maximum != count):
            raise RuntimeError(
                f"Non-continuous IDs in {table}: min={minimum}, max={maximum}, count={count}"
            )


def build_database(args: argparse.Namespace) -> dict[str, int]:
    database_path = args.database.resolve()
    schema_path = args.schema.resolve()
    seed_path = args.seed_data.resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = database_path.with_suffix(database_path.suffix + ".tmp")

    if temporary_path.exists():
        temporary_path.unlink()

    connection = sqlite3.connect(temporary_path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(schema_path.read_text(encoding="utf-8"))
        connection.executescript(seed_path.read_text(encoding="utf-8"))
        generated_counts = insert_generated_rows(connection, args)
        validate_continuous_ids(connection)
        connection.commit()

        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"SQLite integrity_check failed: {integrity}")
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_key_errors:
            raise RuntimeError(f"SQLite foreign_key_check failed: {foreign_key_errors[:5]}")
    except Exception:
        connection.rollback()
        connection.close()
        temporary_path.unlink(missing_ok=True)
        raise
    else:
        connection.close()

    os.replace(temporary_path, database_path)
    return generated_counts


def main() -> None:
    args = parse_args()
    counts = build_database(args)
    print(f"SQLite business database created: {args.database}")
    print(f"Configuration: seed={args.seed}, start_date={args.start_date}, days={args.days}")
    print("Generated rows (in addition to the hand-written seed rows):")
    for table_name, row_count in counts.items():
        print(f"  {table_name}: {row_count}")


if __name__ == "__main__":
    main()
