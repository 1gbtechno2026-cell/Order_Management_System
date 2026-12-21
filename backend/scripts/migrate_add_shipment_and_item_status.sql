-- ============================================================================
-- Migration 2 (follow-up to migrate_order_line_items.sql):
--   Add split-shipment support to order_items.
--
-- Why this lives on order_items, not orders: marketplaces (Flipkart, etc.)
-- routinely split a multi-product order into separate packages by warehouse -
-- the iPhone ships/invoices separately from the Samsung under the SAME
-- order_id. shipment_id and invoice_number are per-package facts, so they
-- can only be correct at the line level. A header-level shipment_id would
-- silently be wrong the moment a real order splits.
--
-- Same reasoning applies to status: Flipkart's delivery "flyer" data updates
-- status per package, so one variant can read Delivered while a second
-- variant on the same order_id still reads In Transit. item_status_id makes
-- that representable; orders.order_status_id remains as the order's overall/
-- global status (Phase 2 - the application layer - decides how that gets
-- rolled up from item statuses; not addressed by this script).
--
-- Scope: ADDITIVE ALTER on order_items only. orders, ordering_data, and the
-- 141 rows already backfilled by migration 1 are untouched in shape; only
-- new item_status_id values are written (backfilled below), nothing
-- destructive. Runs inside BEGIN/COMMIT with the same validate-or-abort
-- safety net as migration 1.
-- ============================================================================

BEGIN;

ALTER TABLE order_items
    ADD COLUMN shipment_id    VARCHAR(100),
    ADD COLUMN invoice_number VARCHAR(100),
    ADD COLUMN item_status_id INTEGER REFERENCES order_status(status_id);

-- Historical rows predate split-shipment tracking - there's no real
-- shipment_id/invoice_number to backfill, so those stay NULL (exactly as
-- asked: "leave shipment_id and invoice_number NULL for historical data").
-- item_status_id does have a real, known value for every existing row
-- though: the order's own status at the time of this migration, from back
-- when one order_id still meant one status. That's what each item's status
-- honestly was, since no split had happened yet.
UPDATE order_items oi
   SET item_status_id = o.order_status_id
  FROM orders o
 WHERE oi.order_id = o.order_id
   AND oi.item_status_id IS NULL;

-- Every line has a real status now (backfilled above) - enforce it for all
-- future inserts too, so "which package is this item in and how far along
-- is it" is never a gap the app has to work around.
ALTER TABLE order_items
    ALTER COLUMN item_status_id SET NOT NULL;

CREATE INDEX ix_order_items_shipment_id    ON order_items(shipment_id);
CREATE INDEX ix_order_items_invoice_number ON order_items(invoice_number);
CREATE INDEX ix_order_items_item_status_id ON order_items(item_status_id);

DO $$
DECLARE
    total_items BIGINT;
    null_status BIGINT;
BEGIN
    SELECT COUNT(*) INTO total_items FROM order_items;
    SELECT COUNT(*) INTO null_status FROM order_items WHERE item_status_id IS NULL;

    IF null_status <> 0 THEN
        RAISE EXCEPTION 'item_status_id backfill incomplete: % of % rows still NULL', null_status, total_items;
    END IF;

    RAISE NOTICE 'Validation passed: % order_items rows, every one with an item_status_id', total_items;
END $$;

COMMIT;


-- ----------------------------------------------------------------------------
-- Example: one order_id, three variants, split across two shipments -
-- two items ship/invoice together, the third ships separately and is still
-- at an earlier status.
-- ----------------------------------------------------------------------------

BEGIN;

INSERT INTO orders (
    order_id, order_date, order_source, total_amount, pincode, remarks,
    platform_id, order_status_id, customer_type_id, ordered_by, created_by
) VALUES (
    'ORD-DEMO-9002', CURRENT_DATE, 'Manual', 0, '122016',
    'Split-shipment demo: items 1+2 ship together, item 3 ships separately',
    1, 1, 2, 1, 1
);

INSERT INTO order_items (
    order_id, variant_id, quantity, unit_price, line_total,
    shipment_id, invoice_number, item_status_id
) VALUES
    -- Variants 1 and 2: same warehouse, same package, both Delivered.
    ('ORD-DEMO-9002', 1, 1, 15000.00, 15000.00, 'SHIP-A1001', 'INV-A1001', 3),
    ('ORD-DEMO-9002', 2, 1, 22000.00, 22000.00, 'SHIP-A1001', 'INV-A1001', 3),
    -- Variant 3: different warehouse, its own shipment/invoice, still Placed.
    ('ORD-DEMO-9002', 3, 1,  8000.00,  8000.00, 'SHIP-B2002', 'INV-B2002', 1);

UPDATE orders
   SET total_amount = (SELECT SUM(line_total) FROM order_items WHERE order_id = 'ORD-DEMO-9002')
 WHERE order_id = 'ORD-DEMO-9002';

COMMIT;
