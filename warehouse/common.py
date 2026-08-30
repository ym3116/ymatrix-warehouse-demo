"""Shared helpers for warehouse SQL templates."""

from __future__ import annotations

from pathlib import Path

import psycopg

from data_sync.common import DemoError, Settings


PROJECT_ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE_SQL_PATHS = (
    PROJECT_ROOT / "sql" / "ymatrix" / "02_dwd.sql",
    PROJECT_ROOT / "sql" / "ymatrix" / "03_dws.sql",
    PROJECT_ROOT / "sql" / "ymatrix" / "04_ads.sql",
)


def render_sql_template(template: str, settings: Settings) -> str:
    rendered = template
    for token, schema_name in settings.warehouse_schemas.items():
        rendered = rendered.replace(f"${{{token}}}", schema_name)
    if "${" in rendered:
        raise DemoError("Warehouse SQL contains an unknown template variable.")
    return rendered


def execute_sql_file(
    connection: psycopg.Connection, path: Path, settings: Settings
) -> None:
    if not path.is_file():
        raise DemoError(f"Warehouse SQL file not found: {path}")
    script = render_sql_template(path.read_text(encoding="utf-8"), settings)
    with connection.cursor() as cursor:
        for statement in script.split(";"):
            statement = statement.strip()
            if statement:
                cursor.execute(statement)
