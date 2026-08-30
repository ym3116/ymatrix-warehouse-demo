CREATE SCHEMA IF NOT EXISTS ${ADS_SCHEMA};

CREATE TABLE IF NOT EXISTS ${ADS_SCHEMA}.daily_sales (
  report_date DATE NOT NULL,
  daily_gmv NUMERIC(18, 2) NOT NULL,
  daily_order_count BIGINT NOT NULL,
  purchasing_user_count BIGINT NOT NULL,
  sold_quantity BIGINT NOT NULL,
  average_order_value NUMERIC(18, 2) NOT NULL,
  etl_processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
) DISTRIBUTED BY (report_date);

CREATE TABLE IF NOT EXISTS ${ADS_SCHEMA}.product_sales_top10 (
  sales_rank BIGINT NOT NULL,
  product_id BIGINT NOT NULL,
  product_name TEXT NOT NULL,
  category_name TEXT NOT NULL,
  product_gmv NUMERIC(18, 2) NOT NULL,
  sold_quantity BIGINT NOT NULL,
  paid_order_count BIGINT NOT NULL,
  etl_processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
) DISTRIBUTED BY (product_id);

CREATE TABLE IF NOT EXISTS ${ADS_SCHEMA}.user_repeat_rate (
  data_start_date DATE NOT NULL,
  data_end_date DATE NOT NULL,
  purchasing_user_count BIGINT NOT NULL,
  repeat_user_count BIGINT NOT NULL,
  repeat_rate_pct NUMERIC(7, 4) NOT NULL,
  etl_processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
) DISTRIBUTED RANDOMLY;

CREATE TABLE IF NOT EXISTS ${ADS_SCHEMA}.category_sales_share (
  category_name TEXT NOT NULL,
  category_gmv NUMERIC(18, 2) NOT NULL,
  sold_quantity BIGINT NOT NULL,
  paid_order_count BIGINT NOT NULL,
  sales_share_pct NUMERIC(7, 4) NOT NULL,
  etl_processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
) DISTRIBUTED BY (category_name);

TRUNCATE TABLE
  ${ADS_SCHEMA}.daily_sales,
  ${ADS_SCHEMA}.product_sales_top10,
  ${ADS_SCHEMA}.user_repeat_rate,
  ${ADS_SCHEMA}.category_sales_share;

INSERT INTO ${ADS_SCHEMA}.daily_sales (
  report_date,
  daily_gmv,
  daily_order_count,
  purchasing_user_count,
  sold_quantity,
  average_order_value
)
SELECT
  sale_date,
  daily_gmv,
  paid_order_count,
  purchasing_user_count,
  sold_quantity,
  ROUND(daily_gmv / NULLIF(paid_order_count, 0), 2)
FROM ${DWS_SCHEMA}.daily_sales;

INSERT INTO ${ADS_SCHEMA}.product_sales_top10 (
  sales_rank,
  product_id,
  product_name,
  category_name,
  product_gmv,
  sold_quantity,
  paid_order_count
)
SELECT
  sales_rank,
  product_id,
  product_name,
  category_name,
  product_gmv,
  sold_quantity,
  paid_order_count
FROM (
  SELECT
    ROW_NUMBER() OVER (
      ORDER BY product_gmv DESC, product_id
    )::BIGINT AS sales_rank,
    product_id,
    product_name,
    category_name,
    product_gmv,
    sold_quantity,
    paid_order_count
  FROM ${DWS_SCHEMA}.product_sales
) ranked_products
WHERE sales_rank <= 10;

INSERT INTO ${ADS_SCHEMA}.user_repeat_rate (
  data_start_date,
  data_end_date,
  purchasing_user_count,
  repeat_user_count,
  repeat_rate_pct
)
SELECT
  MIN(first_order_date),
  MAX(last_order_date),
  COUNT(*)::BIGINT,
  SUM(CASE WHEN paid_order_count >= 2 THEN 1 ELSE 0 END)::BIGINT,
  ROUND(
    100.0 * SUM(CASE WHEN paid_order_count >= 2 THEN 1 ELSE 0 END)
      / NULLIF(COUNT(*), 0),
    4
  )
FROM ${DWS_SCHEMA}.user_purchase;

INSERT INTO ${ADS_SCHEMA}.category_sales_share (
  category_name,
  category_gmv,
  sold_quantity,
  paid_order_count,
  sales_share_pct
)
SELECT
  category_name,
  category_gmv,
  sold_quantity,
  paid_order_count,
  ROUND(
    100.0 * category_gmv / NULLIF(SUM(category_gmv) OVER (), 0),
    4
  )
FROM ${DWS_SCHEMA}.category_sales;
