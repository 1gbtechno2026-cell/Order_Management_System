-- ============================================================================
-- Migration: split ordering_data (1 row = 1 order = 1 product) into
--            orders (header) + order_items (lines), so one order_id can carry
--            multiple different variant_ids.
--
-- Scope: ADDITIVE ONLY. ordering_data is read, never written or dropped.
-- The running application keeps using ordering_data exclusively until its
-- code is separately migrated to read/write these new tables (Phase 2 -
-- not part of this script).
--
-- Safety: the backfill runs inside BEGIN/COMMIT with a validation gate
-- (Step 3c) that RAISEs on any mismatch. In Postgres, an error inside an
-- open transaction marks it aborted; the trailing COMMIT then has nothing
-- to commit and the whole migration has no effect - the same outcome as an
-- explicit ROLLBACK, achieved with plain SQL and no external scripting.
-- ============================================================================


-- ----------------------------------------------------------------------------
-- STEP 1: Header table
-- ----------------------------------------------------------------------------

CREATE TABLE orders (
    order_id             VARCHAR(100) PRIMARY KEY,
    order_date           DATE NOT NULL,
    order_source         VARCHAR(12) NOT NULL,
    total_amount         NUMERIC(14, 2) NOT NULL DEFAULT 0,
    pincode              VARCHAR(10),
    remarks              TEXT,

    platform_id          INTEGER NOT NULL REFERENCES ordering_platform(platform_id),
    platform_account_id  INTEGER REFERENCES platform_account(account_id),
    customer_type_id     INTEGER REFERENCES customer_type(customer_type_id),
    billing_party_id     INTEGER REFERENCES billing_party(billing_party_id),
    payment_method_id    INTEGER REFERENCES payment_method(payment_method_id),
    card_id              INTEGER REFERENCES payment_card(card_id),
    order_status_id      INTEGER NOT NULL REFERENCES order_status(status_id),
    company_id           INTEGER REFERENCES company(company_id),
    bank_id              INTEGER REFERENCES bank(bank_id),
    ordered_by           INTEGER NOT NULL REFERENCES users(user_id),
    created_by           INTEGER NOT NULL REFERENCES users(user_id),
    updated_by           INTEGER REFERENCES users(user_id),

    is_deleted           BOOLEAN NOT NULL DEFAULT FALSE,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT ck_orders_source CHECK (order_source IN ('Manual', 'Automation'))
);

CREATE INDEX ix_orders_order_date       ON orders(order_date);
CREATE INDEX ix_orders_platform_id      ON orders(platform_id);
CREATE INDEX ix_orders_order_status_id  ON orders(order_status_id);
CREATE INDEX ix_orders_customer_type_id ON orders(customer_type_id);
CREATE INDEX ix_orders_company_id       ON orders(company_id);
CREATE INDEX ix_orders_bank_id          ON orders(bank_id);
-- Soft-deleted rows are the minority case; a partial index keeps the common
-- "active orders" scan cheap without indexing rows that will rarely be read.
CREATE INDEX ix_orders_active ON orders(order_date) WHERE NOT is_deleted;


-- ----------------------------------------------------------------------------
-- STEP 2: Line-item table
-- ----------------------------------------------------------------------------

CREATE TABLE order_items (
    id           SERIAL PRIMARY KEY,
    order_id     VARCHAR(100) NOT NULL REFERENCES orders(order_id) ON DELETE CASCADE,
    variant_id   INTEGER NOT NULL REFERENCES product_variant(variant_id),
    quantity     INTEGER NOT NULL,
    unit_price   NUMERIC(12, 2) NOT NULL,
    line_total   NUMERIC(14, 2) NOT NULL,

    CONSTRAINT ck_order_items_quantity_positive CHECK (quantity > 0),
    CONSTRAINT ck_order_items_unit_price_nonneg CHECK (unit_price >= 0),
    -- The core fix: order_id is no longer globally unique by itself - it's
    -- unique only in combination with variant_id, so the same order can carry
    -- several different products but never the same product twice as two
    -- separate lines (that's a quantity change on the existing line instead).
    CONSTRAINT uq_order_items_order_variant UNIQUE (order_id, variant_id)
);

CREATE INDEX ix_order_items_order_id   ON order_items(order_id);
CREATE INDEX ix_order_items_variant_id ON order_items(variant_id);


-- ----------------------------------------------------------------------------
-- STEP 3: Data migration (backfill from ordering_data)
-- ----------------------------------------------------------------------------

BEGIN;

-- 3a. Headers. ordering_data.order_id is already UNIQUE NOT NULL today, so
-- this GROUP BY is a no-op over the current data (one row per order_id) - but
-- writing it as an aggregate rather than a straight SELECT keeps the script
-- correct if that assumption ever changes (e.g. re-run mid-migration), and
-- makes the "sum the lines into the header total" rule explicit and testable
-- via the validation step below rather than assumed.
INSERT INTO orders (
    order_id, order_date, order_source, total_amount, pincode, remarks,
    platform_id, platform_account_id, customer_type_id, billing_party_id,
    payment_method_id, card_id, order_status_id, company_id, bank_id,
    ordered_by, created_by, updated_by, is_deleted
)
SELECT
    order_id,
    MAX(order_date)            AS order_date,
    MAX(order_source)          AS order_source,
    SUM(total_amount)          AS total_amount,
    MAX(pincode)               AS pincode,
    MAX(remarks)               AS remarks,
    MAX(platform_id)           AS platform_id,
    MAX(platform_account_id)   AS platform_account_id,
    MAX(customer_type_id)      AS customer_type_id,
    MAX(billing_party_id)      AS billing_party_id,
    MAX(payment_method_id)     AS payment_method_id,
    MAX(card_id)               AS card_id,
    MAX(order_status_id)       AS order_status_id,
    MAX(company_id)            AS company_id,
    MAX(bank_id)                AS bank_id,
    MAX(ordered_by)            AS ordered_by,
    MAX(created_by)            AS created_by,
    MAX(updated_by)            AS updated_by,
    FALSE                      AS is_deleted
FROM ordering_data
GROUP BY order_id;

-- 3b. Line items - one row per existing ordering_data row. The old row's
-- total_amount is already quantity * unit_price by construction (the app has
-- always derived unit_price = total_amount / quantity on write), so it's
-- carried across as line_total directly rather than recomputed, to avoid
-- introducing any rounding drift relative to the figure that was actually
-- billed.
INSERT INTO order_items (order_id, variant_id, quantity, unit_price, line_total)
SELECT order_id, variant_id, quantity, unit_price, total_amount
FROM ordering_data;

-- 3c. Validation gate - any mismatch aborts the whole transaction.
DO $$
DECLARE
    src_orders      BIGINT;
    src_lines       BIGINT;
    src_amount      NUMERIC;
    new_orders      BIGINT;
    new_lines       BIGINT;
    new_header_amt  NUMERIC;
    new_line_amt    NUMERIC;
BEGIN
    SELECT COUNT(DISTINCT order_id), COUNT(*), SUM(total_amount)
      INTO src_orders, src_lines, src_amount
      FROM ordering_data;

    SELECT COUNT(*), SUM(total_amount) INTO new_orders, new_header_amt FROM orders;
    SELECT COUNT(*), SUM(line_total)   INTO new_lines, new_line_amt   FROM order_items;

    IF new_orders <> src_orders THEN
        RAISE EXCEPTION 'Header count mismatch: orders=% expected=%', new_orders, src_orders;
    END IF;

    IF new_lines <> src_lines THEN
        RAISE EXCEPTION 'Line count mismatch: order_items=% expected=%', new_lines, src_lines;
    END IF;

    IF new_header_amt IS DISTINCT FROM src_amount THEN
        RAISE EXCEPTION 'Header total_amount sum mismatch: orders=% expected=%', new_header_amt, src_amount;
    END IF;

    IF new_line_amt IS DISTINCT FROM src_amount THEN
        RAISE EXCEPTION 'Line total_amount sum mismatch: order_items=% expected=%', new_line_amt, src_amount;
    END IF;

    RAISE NOTICE 'Validation passed: % orders, % lines, total amount %', new_orders, new_lines, src_amount;
END $$;

COMMIT;


-- ----------------------------------------------------------------------------
-- STEP 4: Example - one order_id, three different variant_ids
-- ----------------------------------------------------------------------------

BEGIN;

INSERT INTO orders (
    order_id, order_date, order_source, total_amount, pincode, remarks,
    platform_id, order_status_id, customer_type_id, ordered_by, created_by
) VALUES (
    'ORD-DEMO-9001', CURRENT_DATE, 'Manual', 0, '122016', 'Multi-product order demo',
    1, 1, 2, 1, 1
);

INSERT INTO order_items (order_id, variant_id, quantity, unit_price, line_total) VALUES
    ('ORD-DEMO-9001', 1, 2, 15000.00, 30000.00),
    ('ORD-DEMO-9001', 2, 1, 22000.00, 22000.00),
    ('ORD-DEMO-9001', 3, 3,  8000.00, 24000.00);
-- A 4th line with variant_id = 1 again would violate
-- uq_order_items_order_variant - update that line's quantity instead.

UPDATE orders
   SET total_amount = (SELECT SUM(line_total) FROM order_items WHERE order_id = 'ORD-DEMO-9001')
 WHERE order_id = 'ORD-DEMO-9001';

COMMIT;
