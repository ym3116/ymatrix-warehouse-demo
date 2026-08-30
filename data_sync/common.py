"""Shared configuration and database helpers for the synchronization workflow."""

from __future__ import annotations

import os
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Iterator, Sequence

import psycopg
from dotenv import load_dotenv
from psycopg import sql


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = PROJECT_ROOT / ".env"
ODS_DDL_PATH = PROJECT_ROOT / "sql" / "ymatrix" / "01_ods_schema.sql"
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MONEY_SCALE = Decimal("0.01")


class DemoError(RuntimeError):
    """An expected, user-actionable demo error."""


@dataclass(frozen=True)
class TableSpec:
    name: str
    id_column: str
    columns: tuple[str, ...]
    money_columns: frozenset[str] = frozenset()
    timestamp_columns: frozenset[str] = frozenset()


TABLES = (
    TableSpec(
        name="users",
        id_column="user_id",
        columns=(
            "user_id",
            "full_name",
            "email",
            "city",
            "user_status",
            "registered_at",
            "updated_at",
        ),
        timestamp_columns=frozenset({"registered_at", "updated_at"}),
    ),
    TableSpec(
        name="products",
        id_column="product_id",
        columns=(
            "product_id",
            "product_name",
            "category_name",
            "list_price",
            "product_status",
            "created_at",
            "updated_at",
        ),
        money_columns=frozenset({"list_price"}),
        timestamp_columns=frozenset({"created_at", "updated_at"}),
    ),
    TableSpec(
        name="orders",
        id_column="order_id",
        columns=(
            "order_id",
            "user_id",
            "order_status",
            "currency",
            "ordered_at",
            "updated_at",
        ),
        timestamp_columns=frozenset({"ordered_at", "updated_at"}),
    ),
    TableSpec(
        name="order_items",
        id_column="order_item_id",
        columns=(
            "order_item_id",
            "order_id",
            "product_id",
            "quantity",
            "unit_price",
            "discount_amount",
            "created_at",
        ),
        money_columns=frozenset({"unit_price", "discount_amount"}),
        timestamp_columns=frozenset({"created_at"}),
    ),
    TableSpec(
        name="payments",
        id_column="payment_id",
        columns=(
            "payment_id",
            "order_id",
            "payment_status",
            "payment_method",
            "paid_amount",
            "transaction_ref",
            "paid_at",
            "created_at",
            "updated_at",
        ),
        money_columns=frozenset({"paid_amount"}),
        timestamp_columns=frozenset({"paid_at", "created_at", "updated_at"}),
    ),
)


@dataclass(frozen=True)
class Settings:
    sqlite_db_path: Path
    host: str
    port: int
    database: str
    user: str
    password: str
    sslmode: str
    connect_timeout: int
    schema: str
    dwd_schema: str
    dws_schema: str
    ads_schema: str

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv(ENV_PATH, override=False)

        required = (
            "SQLITE_DB_PATH",
            "YMATRIX_HOST",
            "YMATRIX_PORT",
            "YMATRIX_DATABASE",
            "YMATRIX_USER",
            "YMATRIX_PASSWORD",
        )
        missing = [name for name in required if not os.getenv(name, "").strip()]
        if missing:
            joined = ", ".join(missing)
            raise DemoError(
                f"Missing required configuration: {joined}. "
                "Copy .env.example to .env and fill in your YMatrix values."
            )

        password = os.environ["YMATRIX_PASSWORD"]
        if password in {"change_me", "your-ymatrix-password"}:
            raise DemoError("YMATRIX_PASSWORD still contains the example placeholder.")

        try:
            port = int(os.environ["YMATRIX_PORT"])
            connect_timeout = int(os.getenv("YMATRIX_CONNECT_TIMEOUT", "10"))
        except ValueError as error:
            raise DemoError(
                "YMATRIX_PORT and YMATRIX_CONNECT_TIMEOUT must be integers."
            ) from error
        if not 1 <= port <= 65535:
            raise DemoError("YMATRIX_PORT must be between 1 and 65535.")
        if connect_timeout <= 0:
            raise DemoError("YMATRIX_CONNECT_TIMEOUT must be positive.")

        schema_variables = {
            "YMATRIX_SCHEMA": os.getenv("YMATRIX_SCHEMA", "ods").strip(),
            "YMATRIX_DWD_SCHEMA": os.getenv("YMATRIX_DWD_SCHEMA", "dwd").strip(),
            "YMATRIX_DWS_SCHEMA": os.getenv("YMATRIX_DWS_SCHEMA", "dws").strip(),
            "YMATRIX_ADS_SCHEMA": os.getenv("YMATRIX_ADS_SCHEMA", "ads").strip(),
        }
        for variable, schema_name in schema_variables.items():
            if not IDENTIFIER_PATTERN.fullmatch(schema_name):
                raise DemoError(
                    f"{variable} must start with a letter or underscore and contain "
                    "only letters, numbers, and underscores."
                )
        if len(set(schema_variables.values())) != len(schema_variables):
            raise DemoError("ODS, DWD, DWS, and ADS schema names must be distinct.")

        source_path = Path(os.environ["SQLITE_DB_PATH"]).expanduser()
        if not source_path.is_absolute():
            source_path = PROJECT_ROOT / source_path

        return cls(
            sqlite_db_path=source_path,
            host=os.environ["YMATRIX_HOST"].strip(),
            port=port,
            database=os.environ["YMATRIX_DATABASE"].strip(),
            user=os.environ["YMATRIX_USER"].strip(),
            password=password,
            sslmode=os.getenv("YMATRIX_SSLMODE", "prefer").strip(),
            connect_timeout=connect_timeout,
            schema=schema_variables["YMATRIX_SCHEMA"],
            dwd_schema=schema_variables["YMATRIX_DWD_SCHEMA"],
            dws_schema=schema_variables["YMATRIX_DWS_SCHEMA"],
            ads_schema=schema_variables["YMATRIX_ADS_SCHEMA"],
        )

    @property
    def target_label(self) -> str:
        return f"{self.user}@{self.host}:{self.port}/{self.database}"

    @property
    def warehouse_schemas(self) -> dict[str, str]:
        return {
            "ODS_SCHEMA": self.schema,
            "DWD_SCHEMA": self.dwd_schema,
            "DWS_SCHEMA": self.dws_schema,
            "ADS_SCHEMA": self.ads_schema,
        }


def connect_target(settings: Settings) -> psycopg.Connection:
    return psycopg.connect(
        host=settings.host,
        port=settings.port,
        dbname=settings.database,
        user=settings.user,
        password=settings.password,
        sslmode=settings.sslmode,
        connect_timeout=settings.connect_timeout,
        application_name="ymatrix-warehouse-demo",
    )


@contextmanager
def connect_source(settings: Settings) -> Iterator[sqlite3.Connection]:
    if not settings.sqlite_db_path.is_file():
        raise DemoError(
            f"SQLite database not found: {settings.sqlite_db_path}. Run make generate first."
        )
    connection = sqlite3.connect(
        f"{settings.sqlite_db_path.resolve().as_uri()}?mode=ro", uri=True
    )
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        yield connection
    finally:
        connection.close()


def validate_source_schema(connection: sqlite3.Connection) -> None:
    for table in TABLES:
        rows = connection.execute(f'PRAGMA table_info("{table.name}")').fetchall()
        actual_columns = tuple(row[1] for row in rows)
        if actual_columns != table.columns:
            raise DemoError(
                f"Unexpected SQLite schema for {table.name}: "
                f"expected {table.columns}, found {actual_columns}."
            )


def source_counts(connection: sqlite3.Connection) -> dict[str, int]:
    return {
        table.name: connection.execute(
            f'SELECT COUNT(*) FROM "{table.name}"'
        ).fetchone()[0]
        for table in TABLES
    }


def source_key_range(
    connection: sqlite3.Connection, table: TableSpec
) -> tuple[int | None, int | None]:
    row = connection.execute(
        f'SELECT MIN("{table.id_column}"), MAX("{table.id_column}") '
        f'FROM "{table.name}"'
    ).fetchone()
    return row[0], row[1]


def transform_row(table: TableSpec, row: Sequence[object]) -> tuple[object, ...]:
    transformed: list[object] = []
    for column, value in zip(table.columns, row, strict=True):
        if value is None:
            transformed.append(None)
        elif column in table.money_columns:
            transformed.append(Decimal(str(value)).quantize(MONEY_SCALE))
        elif column in table.timestamp_columns:
            transformed.append(datetime.fromisoformat(str(value)))
        else:
            transformed.append(value)
    return tuple(transformed)


def iter_source_batches(
    connection: sqlite3.Connection, table: TableSpec, batch_size: int = 1_000
) -> Iterator[list[tuple[object, ...]]]:
    columns = ", ".join(f'"{column}"' for column in table.columns)
    cursor = connection.execute(
        f'SELECT {columns} FROM "{table.name}" ORDER BY "{table.id_column}"'
    )
    while rows := cursor.fetchmany(batch_size):
        yield [transform_row(table, row) for row in rows]


def render_ods_ddl(settings: Settings) -> str:
    if not ODS_DDL_PATH.is_file():
        raise DemoError(f"ODS DDL file not found: {ODS_DDL_PATH}")
    return ODS_DDL_PATH.read_text(encoding="utf-8").replace(
        "${ODS_SCHEMA}", settings.schema
    )


def execute_ods_ddl(
    connection: psycopg.Connection, settings: Settings
) -> None:
    ddl = render_ods_ddl(settings)
    with connection.cursor() as cursor:
        for statement in ddl.split(";"):
            statement = statement.strip()
            if statement:
                cursor.execute(statement)


def qualified_table(schema: str, table: str) -> sql.Composed:
    return sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(table))


def target_count(
    connection: psycopg.Connection, schema: str, table: TableSpec
) -> int:
    query = sql.SQL("SELECT COUNT(*) FROM {}").format(
        qualified_table(schema, table.name)
    )
    with connection.cursor() as cursor:
        cursor.execute(query)
        return cursor.fetchone()[0]


def target_key_range(
    connection: psycopg.Connection, schema: str, table: TableSpec
) -> tuple[int | None, int | None]:
    query = sql.SQL("SELECT MIN({id}), MAX({id}) FROM {table}").format(
        id=sql.Identifier(table.id_column),
        table=qualified_table(schema, table.name),
    )
    with connection.cursor() as cursor:
        cursor.execute(query)
        row = cursor.fetchone()
        return row[0], row[1]


def format_counts(counts: dict[str, int]) -> Iterable[str]:
    for table in TABLES:
        yield f"{table.name}={counts[table.name]}"
