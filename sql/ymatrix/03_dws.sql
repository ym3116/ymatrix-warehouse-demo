CREATE SCHEMA IF NOT EXISTS ${DWS_SCHEMA};

CREATE TABLE IF NOT EXISTS ${DWS_SCHEMA}.daily_sales (
  sale_date DATE NOT NULL,
  daily_gmv NUMERIC(18, 2) NOT NULL,
  paid_order_count BIGINT NOT NULL,
  purchasing_user_count BIGINT NOT NULL,
  sold_quantity BIGINT NOT NULL,
  etl_processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
) DISTRIBUTED BY (sale_date);

CREATE TABLE IF NOT EXISTS ${DWS_SCHEMA}.product_sales (
  product_id BIGINT NOT NULL,
  product_name TEXT NOT NULL,
  category_name TEXT NOT NULL,
  product_gmv NUMERIC(18, 2) NOT NULL,
  sold_quantity BIGINT NOT NULL,
  paid_order_count BIGINT NOT NULL,
  purchasing_user_count BIGINT NOT NULL,
  etl_processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
) DISTRIBUTED BY (product_id);

CREATE TABLE IF NOT EXISTS ${DWS_SCHEMA}.user_purchase (
  user_id BIGINT NOT NULL,
  full_name TEXT NOT NULL,
  city TEXT NOT NULL,
  paid_order_count BIGINT NOT NULL,
  purchase_gmv NUMERIC(18, 2) NOT NULL,
  first_order_date DATE NOT NULL,
  last_order_date DATE NOT NULL,
  etl_processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
) DISTRIBUTED BY (user_id);

CREATE TABLE IF NOT EXISTS ${DWS_SCHEMA}.category_sales (
  category_name TEXT NOT NULL,
  category_gmv NUMERIC(18, 2) NOT NULL,
  sold_quantity BIGINT NOT NULL,
  paid_order_count BIGINT NOT NULL,
  purchasing_user_count BIGINT NOT NULL,
  etl_processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
) DISTRIBUTED BY (category_name);

TRUNCATE TABLE
  ${DWS_SCHEMA}.daily_sales,
  ${DWS_SCHEMA}.product_sales,
  ${DWS_SCHEMA}.user_purchase,
  ${DWS_SCHEMA}.category_sales;

INSERT INTO ${DWS_SCHEMA}.daily_sales (
  sale_date,
  daily_gmv,
  paid_order_count,
  purchasing_user_count,
  sold_quantity
)
SELECT
  order_date,
  SUM(net_amount)::NUMERIC(18, 2),
  COUNT(*)::BIGINT,
  COUNT(DISTINCT user_id)::BIGINT,
  SUM(total_quantity)::BIGINT
FROM ${DWD_SCHEMA}.order_detail
WHERE is_valid_order
GROUP BY order_date;

INSERT INTO ${DWS_SCHEMA}.product_sales (
  product_id,
  product_name,
  category_name,
  product_gmv,
  sold_quantity,
  paid_order_count,
  purchasing_user_count
)
SELECT
  product_id,
  product_name,
  category_name,
  SUM(net_amount)::NUMERIC(18, 2),
  SUM(quantity)::BIGINT,
  COUNT(DISTINCT order_id)::BIGINT,
  COUNT(DISTINCT user_id)::BIGINT
FROM ${DWD_SCHEMA}.order_item_detail
WHERE is_valid_order
GROUP BY product_id, product_name, category_name;

INSERT INTO ${DWS_SCHEMA}.user_purchase (
  user_id,
  full_name,
  city,
  paid_order_count,
  purchase_gmv,
  first_order_date,
  last_order_date
)
SELECT
  user_id,
  full_name,
  city,
  COUNT(*)::BIGINT,
  SUM(net_amount)::NUMERIC(18, 2),
  MIN(order_date),
  MAX(order_date)
FROM ${DWD_SCHEMA}.order_detail
WHERE is_valid_order
GROUP BY user_id, full_name, city;

INSERT INTO ${DWS_SCHEMA}.category_sales (
  category_name,
  category_gmv,
  sold_quantity,
  paid_order_count,
  purchasing_user_count
)
SELECT
  category_name,
  SUM(net_amount)::NUMERIC(18, 2),
  SUM(quantity)::BIGINT,
  COUNT(DISTINCT order_id)::BIGINT,
  COUNT(DISTINCT user_id)::BIGINT
FROM ${DWD_SCHEMA}.order_item_detail
WHERE is_valid_order
GROUP BY category_name;
