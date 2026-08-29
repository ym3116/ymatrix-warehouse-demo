PRAGMA foreign_keys = ON;

CREATE TABLE users (
  user_id INTEGER NOT NULL PRIMARY KEY,
  full_name TEXT NOT NULL,
  email TEXT NOT NULL COLLATE NOCASE,
  city TEXT NOT NULL,
  user_status TEXT NOT NULL DEFAULT 'ACTIVE',
  registered_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  CONSTRAINT uk_users_email UNIQUE (email),
  CONSTRAINT chk_users_status
    CHECK (user_status IN ('ACTIVE', 'INACTIVE'))
);

CREATE INDEX idx_users_registered_at ON users (registered_at);

CREATE TABLE products (
  product_id INTEGER NOT NULL PRIMARY KEY,
  product_name TEXT NOT NULL,
  category_name TEXT NOT NULL,
  list_price NUMERIC NOT NULL,
  product_status TEXT NOT NULL DEFAULT 'ACTIVE',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  CONSTRAINT chk_products_price CHECK (list_price >= 0),
  CONSTRAINT chk_products_status
    CHECK (product_status IN ('ACTIVE', 'INACTIVE'))
);

CREATE INDEX idx_products_category ON products (category_name);

CREATE TABLE orders (
  order_id INTEGER NOT NULL PRIMARY KEY,
  user_id INTEGER NOT NULL,
  order_status TEXT NOT NULL,
  currency TEXT NOT NULL DEFAULT 'CNY',
  ordered_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  CONSTRAINT fk_orders_user
    FOREIGN KEY (user_id) REFERENCES users (user_id),
  CONSTRAINT chk_orders_status
    CHECK (order_status IN ('PENDING', 'PAID', 'CANCELLED', 'REFUNDED'))
);

CREATE INDEX idx_orders_user_time ON orders (user_id, ordered_at);
CREATE INDEX idx_orders_status_time ON orders (order_status, ordered_at);

CREATE TABLE order_items (
  order_item_id INTEGER NOT NULL PRIMARY KEY,
  order_id INTEGER NOT NULL,
  product_id INTEGER NOT NULL,
  quantity INTEGER NOT NULL,
  unit_price NUMERIC NOT NULL,
  discount_amount NUMERIC NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  CONSTRAINT uk_order_items_order_product UNIQUE (order_id, product_id),
  CONSTRAINT fk_order_items_order
    FOREIGN KEY (order_id) REFERENCES orders (order_id),
  CONSTRAINT fk_order_items_product
    FOREIGN KEY (product_id) REFERENCES products (product_id),
  CONSTRAINT chk_order_items_quantity CHECK (quantity > 0),
  CONSTRAINT chk_order_items_price CHECK (unit_price >= 0),
  CONSTRAINT chk_order_items_discount
    CHECK (discount_amount >= 0 AND discount_amount <= quantity * unit_price)
);

CREATE INDEX idx_order_items_product ON order_items (product_id);

CREATE TABLE payments (
  payment_id INTEGER NOT NULL PRIMARY KEY,
  order_id INTEGER NOT NULL,
  payment_status TEXT NOT NULL,
  payment_method TEXT NOT NULL,
  paid_amount NUMERIC NOT NULL,
  transaction_ref TEXT,
  paid_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  CONSTRAINT uk_payments_transaction_ref UNIQUE (transaction_ref),
  CONSTRAINT fk_payments_order
    FOREIGN KEY (order_id) REFERENCES orders (order_id),
  CONSTRAINT chk_payments_status
    CHECK (payment_status IN ('PENDING', 'SUCCESS', 'FAILED', 'REFUNDED')),
  CONSTRAINT chk_payments_amount CHECK (paid_amount >= 0),
  CONSTRAINT chk_payments_paid_at CHECK (
    (payment_status IN ('SUCCESS', 'REFUNDED') AND paid_at IS NOT NULL)
    OR
    (payment_status IN ('PENDING', 'FAILED') AND paid_at IS NULL)
  )
);

CREATE INDEX idx_payments_order_status ON payments (order_id, payment_status);
CREATE INDEX idx_payments_paid_at ON payments (paid_at);

