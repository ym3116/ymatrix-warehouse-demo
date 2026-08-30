"""Generate a self-contained offline HTML dashboard from YMatrix ADS tables."""

from __future__ import annotations

import argparse
import html
import os
import sys
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Sequence

import psycopg

from data_sync.common import DemoError, PROJECT_ROOT, Settings, connect_target
from warehouse.common import render_sql_template


@dataclass(frozen=True)
class DashboardData:
    daily: list[tuple]
    products: list[tuple]
    repeat_rate: tuple
    categories: list[tuple]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate an offline business dashboard from YMatrix ADS."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results/dashboard.html"),
        help="HTML output path (default: results/dashboard.html)",
    )
    return parser.parse_args()


def query_rows(
    connection: psycopg.Connection, settings: Settings, query: str
) -> list[tuple]:
    rendered = render_sql_template(query, settings)
    with connection.cursor() as cursor:
        cursor.execute(rendered)
        return cursor.fetchall()


def load_data(
    connection: psycopg.Connection, settings: Settings
) -> DashboardData:
    daily = query_rows(
        connection,
        settings,
        """
        SELECT
          report_date,
          daily_gmv,
          daily_order_count,
          purchasing_user_count,
          sold_quantity,
          average_order_value
        FROM ${ADS_SCHEMA}.daily_sales
        ORDER BY report_date
        """,
    )
    products = query_rows(
        connection,
        settings,
        """
        SELECT
          sales_rank,
          product_id,
          product_name,
          category_name,
          product_gmv,
          sold_quantity,
          paid_order_count
        FROM ${ADS_SCHEMA}.product_sales_top10
        ORDER BY sales_rank
        """,
    )
    repeat_rows = query_rows(
        connection,
        settings,
        """
        SELECT
          data_start_date,
          data_end_date,
          purchasing_user_count,
          repeat_user_count,
          repeat_rate_pct
        FROM ${ADS_SCHEMA}.user_repeat_rate
        """,
    )
    categories = query_rows(
        connection,
        settings,
        """
        SELECT
          category_name,
          category_gmv,
          sold_quantity,
          paid_order_count,
          sales_share_pct
        FROM ${ADS_SCHEMA}.category_sales_share
        ORDER BY category_gmv DESC, category_name
        """,
    )

    if not daily or not products or not categories or len(repeat_rows) != 1:
        raise DemoError(
            "ADS report data is missing or empty. Run make warehouse first."
        )
    return DashboardData(daily, products, repeat_rows[0], categories)


def money(value: Decimal | int | float) -> str:
    return f"¥{Decimal(value):,.2f}"


def integer(value: int | Decimal) -> str:
    return f"{int(value):,}"


def percent(value: Decimal | int | float) -> str:
    return f"{Decimal(value):.2f}%"


def safe(value: object) -> str:
    return html.escape(str(value), quote=True)


def shorten(value: object, length: int = 28) -> str:
    text = str(value)
    return text if len(text) <= length else text[: length - 1] + "…"


def make_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    header_html = "".join(f"<th>{safe(header)}</th>" for header in headers)
    body_html = "".join(
        "<tr>" + "".join(f"<td>{safe(cell)}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    return (
        '<div class="table-wrap"><table><thead><tr>'
        + header_html
        + "</tr></thead><tbody>"
        + body_html
        + "</tbody></table></div>"
    )


def trend_chart(daily: list[tuple]) -> str:
    width, height = 1000, 340
    left, right, top, bottom = 76, 62, 30, 54
    plot_width = width - left - right
    plot_height = height - top - bottom
    gmv_values = [float(row[1]) for row in daily]
    order_values = [float(row[2]) for row in daily]
    max_gmv = max(max(gmv_values), 1.0)
    max_orders = max(max(order_values), 1.0)
    count = len(daily)

    def x(index: int) -> float:
        return left + (plot_width * index / max(count - 1, 1))

    def y(value: float, maximum: float) -> float:
        return top + plot_height - plot_height * value / maximum

    grid: list[str] = []
    for tick in range(5):
        ratio = tick / 4
        y_pos = top + plot_height * (1 - ratio)
        grid.append(
            f'<line class="grid" x1="{left}" y1="{y_pos:.1f}" '
            f'x2="{width - right}" y2="{y_pos:.1f}" />'
        )
        grid.append(
            f'<text class="axis-label" x="{left - 10}" y="{y_pos + 4:.1f}" '
            f'text-anchor="end">¥{max_gmv * ratio:,.0f}</text>'
        )
        grid.append(
            f'<text class="axis-label" x="{width - right + 10}" '
            f'y="{y_pos + 4:.1f}" text-anchor="start">'
            f'{max_orders * ratio:,.0f}</text>'
        )

    label_indexes = sorted(
        {round((count - 1) * step / min(4, max(count - 1, 1))) for step in range(min(5, count))}
    )
    x_labels = [
        f'<text class="axis-label" x="{x(index):.1f}" y="{height - 18}" '
        f'text-anchor="middle">{safe(daily[index][0])}</text>'
        for index in label_indexes
    ]
    gmv_points = " ".join(
        f"{x(index):.1f},{y(value, max_gmv):.1f}"
        for index, value in enumerate(gmv_values)
    )
    order_points = " ".join(
        f"{x(index):.1f},{y(value, max_orders):.1f}"
        for index, value in enumerate(order_values)
    )
    dots: list[str] = []
    for index, row in enumerate(daily):
        dots.append(
            f'<circle class="dot dot-gmv" cx="{x(index):.1f}" '
            f'cy="{y(gmv_values[index], max_gmv):.1f}" r="2.8">'
            f'<title>{safe(row[0])} GMV {safe(money(row[1]))}</title></circle>'
        )
        dots.append(
            f'<circle class="dot dot-orders" cx="{x(index):.1f}" '
            f'cy="{y(order_values[index], max_orders):.1f}" r="2.8">'
            f'<title>{safe(row[0])} 订单 {safe(integer(row[2]))}</title></circle>'
        )

    return f"""
    <svg class="chart" viewBox="0 0 {width} {height}" role="img"
         aria-label="每日 GMV 与订单数趋势图">
      <title>每日 GMV 与每日订单数</title>
      {''.join(grid)}
      <polyline class="line line-gmv" points="{gmv_points}" />
      <polyline class="line line-orders" points="{order_points}" />
      {''.join(dots)}
      {''.join(x_labels)}
      <g class="legend">
        <line class="line line-gmv" x1="{left}" y1="14" x2="{left + 28}" y2="14" />
        <text x="{left + 36}" y="18">GMV（左轴）</text>
        <line class="line line-orders" x1="{left + 150}" y1="14" x2="{left + 178}" y2="14" />
        <text x="{left + 186}" y="18">订单数（右轴）</text>
      </g>
    </svg>
    """


def product_chart(products: list[tuple]) -> str:
    width = 1000
    row_height = 48
    height = 36 + row_height * len(products)
    left, right = 250, 100
    chart_width = width - left - right
    max_value = max(float(row[4]) for row in products) or 1.0
    parts = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
        'aria-label="商品销售 Top 10 横向柱状图">',
        "<title>商品销售 Top 10</title>",
    ]
    for index, row in enumerate(products):
        rank, _, name, _, gmv, _, _ = row
        y_pos = 22 + index * row_height
        bar_width = chart_width * float(gmv) / max_value
        label = f"#{rank} {shorten(name)}"
        parts.extend(
            (
                f'<text class="bar-label" x="{left - 12}" y="{y_pos + 19}" '
                f'text-anchor="end">{safe(label)}</text>',
                f'<rect class="bar product-bar" x="{left}" y="{y_pos}" '
                f'width="{bar_width:.1f}" height="28" rx="7">'
                f'<title>{safe(name)} {safe(money(gmv))}</title></rect>',
                f'<text class="bar-value" x="{left + bar_width + 10:.1f}" '
                f'y="{y_pos + 19}">{safe(money(gmv))}</text>',
            )
        )
    parts.append("</svg>")
    return "".join(parts)


def category_chart(categories: list[tuple]) -> str:
    width = 1000
    row_height = 48
    height = 36 + row_height * len(categories)
    left, right = 190, 100
    chart_width = width - left - right
    max_share = max(float(row[4]) for row in categories) or 1.0
    parts = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
        'aria-label="品类销售占比横向柱状图">',
        "<title>品类销售占比</title>",
    ]
    for index, row in enumerate(categories):
        name, _, _, _, share = row
        y_pos = 22 + index * row_height
        bar_width = chart_width * float(share) / max_share
        parts.extend(
            (
                f'<text class="bar-label" x="{left - 12}" y="{y_pos + 19}" '
                f'text-anchor="end">{safe(name)}</text>',
                f'<rect class="bar category-bar" x="{left}" y="{y_pos}" '
                f'width="{bar_width:.1f}" height="28" rx="7">'
                f'<title>{safe(name)} {safe(percent(share))}</title></rect>',
                f'<text class="bar-value" x="{left + bar_width + 10:.1f}" '
                f'y="{y_pos + 19}">{safe(percent(share))}</text>',
            )
        )
    parts.append("</svg>")
    return "".join(parts)


def build_html(data: DashboardData) -> str:
    data_start, data_end, buyers, repeaters, repeat_rate = data.repeat_rate
    total_gmv = sum((Decimal(row[1]) for row in data.daily), Decimal(0))
    total_orders = sum(int(row[2]) for row in data.daily)
    generated_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")

    daily_rows = [
        (
            row[0],
            money(row[1]),
            integer(row[2]),
            integer(row[3]),
            integer(row[4]),
            money(row[5]),
        )
        for row in data.daily
    ]
    product_rows = [
        (
            integer(row[0]),
            row[2],
            row[3],
            money(row[4]),
            integer(row[5]),
            integer(row[6]),
        )
        for row in data.products
    ]
    category_rows = [
        (
            row[0],
            money(row[1]),
            integer(row[2]),
            integer(row[3]),
            percent(row[4]),
        )
        for row in data.categories
    ]

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>电商数仓业务指标看板</title>
  <style>
    :root {{
      color-scheme: light;
      --ink: #17202a;
      --muted: #64748b;
      --line: #dce5ef;
      --panel: rgba(255, 255, 255, 0.92);
      --navy: #173b57;
      --teal: #168c82;
      --coral: #e16f51;
      --gold: #dca33b;
      --canvas: #f3f7fa;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      color: var(--ink);
      background:
        radial-gradient(circle at 15% 0%, rgba(22, 140, 130, .12), transparent 30rem),
        radial-gradient(circle at 100% 10%, rgba(225, 111, 81, .10), transparent 32rem),
        var(--canvas);
      font-family: Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI",
        "PingFang SC", "Microsoft YaHei", sans-serif;
      line-height: 1.55;
    }}
    main {{ width: min(1180px, calc(100% - 32px)); margin: 0 auto; padding: 48px 0 72px; }}
    .hero {{
      color: white;
      padding: 40px;
      border-radius: 24px;
      background: linear-gradient(130deg, #102c42, #165c65 70%, #1c7d72);
      box-shadow: 0 22px 60px rgba(16, 44, 66, .18);
    }}
    .eyebrow {{ margin: 0 0 8px; color: #9fe1d8; font-size: 13px; font-weight: 800;
      letter-spacing: .14em; text-transform: uppercase; }}
    h1 {{ margin: 0; font-size: clamp(30px, 5vw, 52px); line-height: 1.12; letter-spacing: -.03em; }}
    .hero p {{ margin: 16px 0 0; color: #d8e7ec; }}
    .hero-meta {{ display: flex; flex-wrap: wrap; gap: 10px 24px; margin-top: 26px; font-size: 14px; }}
    .hero-meta span {{ display: inline-flex; align-items: center; gap: 8px; }}
    .hero-meta span::before {{ content: ""; width: 7px; height: 7px; border-radius: 50%; background: #75d6c8; }}
    .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin: 22px 0; }}
    .kpi, .panel {{ background: var(--panel); border: 1px solid rgba(210, 223, 235, .9);
      box-shadow: 0 12px 36px rgba(38, 64, 87, .07); }}
    .kpi {{ padding: 22px; border-radius: 18px; }}
    .kpi-label {{ color: var(--muted); font-size: 13px; font-weight: 750; }}
    .kpi-value {{ margin-top: 6px; color: var(--navy); font-size: clamp(25px, 3vw, 36px);
      font-weight: 800; letter-spacing: -.035em; }}
    .kpi-note {{ margin-top: 4px; color: var(--muted); font-size: 12px; }}
    .panel {{ margin-top: 18px; padding: 28px; border-radius: 20px; }}
    .panel-head {{ display: flex; align-items: end; justify-content: space-between; gap: 20px; margin-bottom: 16px; }}
    h2 {{ margin: 0; color: var(--navy); font-size: 22px; letter-spacing: -.015em; }}
    .panel-head p, .caption {{ margin: 4px 0 0; color: var(--muted); font-size: 13px; }}
    .chart {{ display: block; width: 100%; height: auto; overflow: visible; }}
    .grid {{ stroke: #dbe5ec; stroke-width: 1; }}
    .axis-label {{ fill: #6b7d8d; font-size: 11px; }}
    .line {{ fill: none; stroke-width: 3; stroke-linejoin: round; stroke-linecap: round; }}
    .line-gmv {{ stroke: var(--teal); }}
    .line-orders {{ stroke: var(--coral); }}
    .dot {{ stroke: white; stroke-width: 1.5; }}
    .dot-gmv {{ fill: var(--teal); }}
    .dot-orders {{ fill: var(--coral); }}
    .legend {{ fill: #526576; font-size: 12px; }}
    .bar-label, .bar-value {{ fill: #435466; font-size: 13px; }}
    .bar-value {{ font-weight: 750; }}
    .product-bar {{ fill: var(--teal); }}
    .category-bar {{ fill: var(--gold); }}
    .definitions {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; margin-top: 16px; }}
    .definition {{ padding: 16px; border-left: 4px solid var(--teal); border-radius: 8px;
      background: #f5faf9; }}
    .definition strong {{ display: block; color: var(--navy); }}
    details {{ margin-top: 18px; }}
    summary {{ cursor: pointer; color: var(--navy); font-weight: 750; }}
    .table-wrap {{ margin-top: 14px; overflow-x: auto; border: 1px solid var(--line); border-radius: 12px; }}
    table {{ width: 100%; border-collapse: collapse; background: white; font-size: 13px; }}
    th, td {{ padding: 11px 13px; text-align: right; white-space: nowrap; border-bottom: 1px solid #e9eff4; }}
    th {{ position: sticky; top: 0; color: #496071; background: #eef4f7; font-size: 12px; }}
    th:nth-child(2), td:nth-child(2) {{ text-align: left; }}
    tr:last-child td {{ border-bottom: 0; }}
    footer {{ padding-top: 24px; color: var(--muted); text-align: center; font-size: 12px; }}
    @media (max-width: 820px) {{
      main {{ width: min(100% - 20px, 1180px); padding-top: 20px; }}
      .hero {{ padding: 28px 24px; }}
      .kpis {{ grid-template-columns: repeat(2, 1fr); }}
      .definitions {{ grid-template-columns: 1fr; }}
      .panel {{ padding: 20px 14px; }}
    }}
    @media (max-width: 480px) {{ .kpis {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <main>
    <section class="hero">
      <p class="eyebrow">YMatrix Warehouse Demo</p>
      <h1>电商业务指标看板</h1>
      <p>由 ADS 应用报表层生成的离线页面，展示有效支付订单的核心经营指标。</p>
      <div class="hero-meta">
        <span>数据范围 {safe(data_start)} 至 {safe(data_end)}</span>
        <span>生成时间 {safe(generated_at)}</span>
        <span>口径：PAID 且存在 SUCCESS 支付</span>
      </div>
    </section>

    <section class="kpis" aria-label="核心指标">
      <article class="kpi"><div class="kpi-label">累计 GMV</div>
        <div class="kpi-value">{safe(money(total_gmv))}</div><div class="kpi-note">折后商品金额</div></article>
      <article class="kpi"><div class="kpi-label">有效订单数</div>
        <div class="kpi-value">{safe(integer(total_orders))}</div><div class="kpi-note">去重订单</div></article>
      <article class="kpi"><div class="kpi-label">购买用户数</div>
        <div class="kpi-value">{safe(integer(buyers))}</div><div class="kpi-note">至少一笔有效订单</div></article>
      <article class="kpi"><div class="kpi-label">用户复购率</div>
        <div class="kpi-value">{safe(percent(repeat_rate))}</div>
        <div class="kpi-note">{safe(integer(repeaters))} 位复购用户</div></article>
    </section>

    <section class="panel">
      <div class="panel-head"><div><h2>每日经营趋势</h2>
        <p>每日 GMV 与有效订单数</p></div></div>
      {trend_chart(data.daily)}
      <details><summary>查看每日精确数据</summary>
        {make_table(('日期', 'GMV', '订单数', '购买用户', '销量', '客单价'), daily_rows)}</details>
    </section>

    <section class="panel">
      <div class="panel-head"><div><h2>商品销售 Top 10</h2>
        <p>按统计期内商品 GMV 降序排列</p></div></div>
      {product_chart(data.products)}
      <details><summary>查看商品榜精确数据</summary>
        {make_table(('排名', '商品', '品类', 'GMV', '销量', '订单数'), product_rows)}</details>
    </section>

    <section class="panel">
      <div class="panel-head"><div><h2>品类销售结构</h2>
        <p>各品类 GMV 占全部有效 GMV 的比例</p></div></div>
      {category_chart(data.categories)}
      <details><summary>查看品类精确数据</summary>
        {make_table(('品类', 'GMV', '销量', '订单数', '销售占比'), category_rows)}</details>
    </section>

    <section class="panel">
      <div class="panel-head"><div><h2>指标口径</h2>
        <p>保证查询结果可以被复核和解释</p></div></div>
      <div class="definitions">
        <div class="definition"><strong>每日 GMV</strong>有效订单中，商品数量 × 单价 − 优惠金额。</div>
        <div class="definition"><strong>每日订单数</strong>当天状态为 PAID 且存在 SUCCESS 支付的订单数。</div>
        <div class="definition"><strong>商品销售 Top 10</strong>统计期内按商品 GMV 降序，金额相同时按商品 ID 排序。</div>
        <div class="definition"><strong>用户复购率</strong>至少两笔有效订单的用户数 ÷ 至少一笔有效订单的用户数。</div>
        <div class="definition"><strong>品类销售占比</strong>品类 GMV ÷ 全部品类 GMV，所有品类合计约为 100%。</div>
      </div>
    </section>

    <footer>SQLite → ODS → DWD → DWS → ADS · 静态页面不包含数据库连接信息</footer>
  </main>
</body>
</html>
"""


def resolve_output_path(path: Path) -> Path:
    path = path.expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def write_dashboard(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(content, encoding="utf-8")
    os.replace(temporary_path, path)


def run(output_path: Path, settings: Settings) -> Path:
    with connect_target(settings) as target:
        target.read_only = True
        data = load_data(target, settings)
    resolved_output = resolve_output_path(output_path)
    write_dashboard(resolved_output, build_html(data))
    return resolved_output


def main() -> int:
    args = parse_args()
    try:
        output_path = run(args.output, Settings.load())
    except psycopg.errors.UndefinedTable as error:
        print(
            "[ERROR] ADS tables are missing. Run make warehouse first. "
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
        print(f"[ERROR] Dashboard generation error: {error}", file=sys.stderr)
        return 1
    print(f"[OK] Offline dashboard generated: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
