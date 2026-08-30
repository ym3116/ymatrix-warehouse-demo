CREATE SCHEMA IF NOT EXISTS ${DWD_SCHEMA};

CREATE TABLE IF NOT EXISTS ${DWD_SCHEMA}.order_detail (
  order_id BIGINT NOT NULL,
  user_id BIGINT NOT NULL,
  full_name TEXT NOT NULL,
  city TEXT NOT NULL,
  order_status TEXT NOT NULL,
  currency TEXT NOT NULL,
  ordered_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
  order_date DATE NOT NULL,
  item_count BIGINT NOT NULL,
  total_quantity BIGINT NOT NULL,
  gross_amount NUMERIC(18, 2) NOT NULL,
  discount_amount NUMERIC(18, 2) NOT NULL,
  net_amount NUMERIC(18, 2) NOT NULL,
  successful_payment_count BIGINT NOT NULL,
  successful_paid_amount NUMERIC(18, 2) NOT NULL,
  has_successful_payment BOOLEAN NOT NULL,
  is_valid_order BOOLEAN NOT NULL,
  etl_processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
) DISTRIBUTED BY (order_id);

CREATE TABLE IF NOT EXISTS ${DWD_SCHEMA}.order_item_detail (
  order_item_id BIGINT NOT NULL,
  order_id BIGINT NOT NULL,
  user_id BIGINT NOT NULL,
  city TEXT NOT NULL,
  product_id BIGINT NOT NULL,
  product_name TEXT NOT NULL,
  category_name TEXT NOT NULL,
  order_status TEXT NOT NULL,
  currency TEXT NOT NULL,
  ordered_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
  order_date DATE NOT NULL,
  quantity INTEGER NOT NULL,
  unit_price NUMERIC(18, 2) NOT NULL,
  gross_amount NUMERIC(18, 2) NOT NULL,
  discount_amount NUMERIC(18, 2) NOT NULL,
  net_amount NUMERIC(18, 2) NOT NULL,
  is_valid_order BOOLEAN NOT NULL,
  etl_processed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
) DISTRIBUTED BY (order_id);

TRUNCATE TABLE
  ${DWD_SCHEMA}.order_item_detail,
  ${DWD_SCHEMA}.order_detail;

INSERT INTO ${DWD_SCHEMA}.order_detail (
  order_id,
  user_id,
  full_name,
  city,
  order_status,
  currency,
  ordered_at,
  order_date,
  item_count,
  total_quantity,
  gross_amount,
  discount_amount,
  net_amount,
  successful_payment_count,
  successful_paid_amount,
  has_successful_payment,
  is_valid_order
)
WITH item_summary AS (
  SELECT
    order_id,
    COUNT(*) AS item_count,
    SUM(quantity)::BIGINT AS total_quantity,
    SUM(quantity * unit_price)::NUMERIC(18, 2) AS gross_amount,
    SUM(discount_amount)::NUMERIC(18, 2) AS discount_amount,
    SUM(quantity * unit_price - discount_amount)::NUMERIC(18, 2) AS net_amount
  FROM ${ODS_SCHEMA}.order_items
  GROUP BY order_id
),
payment_summary AS (
  SELECT
    order_id,
    SUM(
      CASE WHEN UPPER(BTRIM(payment_status)) = 'SUCCESS' THEN 1 ELSE 0 END
    )::BIGINT AS successful_payment_count,
    SUM(
      CASE
        WHEN UPPER(BTRIM(payment_status)) = 'SUCCESS' THEN paid_amount
        ELSE 0
      END
    )::NUMERIC(18, 2) AS successful_paid_amount
  FROM ${ODS_SCHEMA}.payments
  GROUP BY order_id
)
SELECT
  o.order_id,
  o.user_id,
  BTRIM(u.full_name),
  BTRIM(u.city),
  UPPER(BTRIM(o.order_status)),
  UPPER(BTRIM(o.currency)),
  o.ordered_at,
  o.ordered_at::DATE,
  i.item_count,
  i.total_quantity,
  i.gross_amount,
  i.discount_amount,
  i.net_amount,
  COALESCE(p.successful_payment_count, 0),
  COALESCE(p.successful_paid_amount, 0)::NUMERIC(18, 2),
  COALESCE(p.successful_payment_count, 0) > 0,
  UPPER(BTRIM(o.order_status)) = 'PAID'
    AND COALESCE(p.successful_payment_count, 0) > 0
FROM ${ODS_SCHEMA}.orders o
JOIN ${ODS_SCHEMA}.users u
  ON u.user_id = o.user_id
JOIN item_summary i
  ON i.order_id = o.order_id
LEFT JOIN payment_summary p
  ON p.order_id = o.order_id;

INSERT INTO ${DWD_SCHEMA}.order_item_detail (
  order_item_id,
  order_id,
  user_id,
  city,
  product_id,
  product_name,
  category_name,
  order_status,
  currency,
  ordered_at,
  order_date,
  quantity,
  unit_price,
  gross_amount,
  discount_amount,
  net_amount,
  is_valid_order
)
SELECT
  i.order_item_id,
  i.order_id,
  o.user_id,
  o.city,
  i.product_id,
  BTRIM(p.product_name),
  BTRIM(p.category_name),
  o.order_status,
  o.currency,
  o.ordered_at,
  o.order_date,
  i.quantity,
  i.unit_price,
  (i.quantity * i.unit_price)::NUMERIC(18, 2),
  i.discount_amount,
  (i.quantity * i.unit_price - i.discount_amount)::NUMERIC(18, 2),
  o.is_valid_order
FROM ${ODS_SCHEMA}.order_items i
JOIN ${DWD_SCHEMA}.order_detail o
  ON o.order_id = i.order_id
JOIN ${ODS_SCHEMA}.products p
  ON p.product_id = i.product_id;
