-- ============================================================================
-- Migration 3 (follow-up to migrate_order_line_items.sql and
-- migrate_add_shipment_and_item_status.sql):
--   Support multiple partial shipments per order_item, with an auto-updating
--   delivered_quantity and status.
--
-- Why this supersedes migration 2's shipment_id/invoice_number columns:
-- those assumed one shipment per item. Real Flipkart flyers arrive in
-- batches - a 10-unit line can get a flyer for 4 units today and the
-- remaining 6 three-plus days later, each with ITS OWN tracking ID and
-- invoice number. A single VARCHAR column can't hold that; it needs its own
-- table, one row per flyer event. Those two columns are still all-NULL (no
-- flyer has ever been imported), so dropping them loses nothing.
--
-- Idempotency: the flyer's own reference id (its first column) is UNIQUE on
-- order_item_shipments, so re-uploading a flyer file that overlaps with one
-- already imported can't double-count delivered_quantity - the duplicate
-- rows simply fail to insert.
--
-- Automatic status: a trigger on order_item_shipments recomputes
-- delivered_quantity and item_status_id from the full set of shipment
-- events every time one is added, changed, or removed - not incremented by
-- the importer, so it can never drift out of sync with the event log, and
-- self-heals if a bad row is ever corrected. Below the item's ordered
-- quantity -> Partially Delivered; at or above it -> Delivered; zero
-- delivered -> status is left alone (ONP/Placed/etc. keep coming from the
-- existing order-level Status Update import, per your workflow).
-- ============================================================================

BEGIN;

-- Insert "Partially Delivered" at its natural place in the fulfillment
-- lifecycle (between Confirmed and Delivered), renumbering sort_order for
-- the statuses after it. sort_order only affects master-data display order,
-- so this is cosmetic, not a behavioral change.
UPDATE order_status SET sort_order = sort_order + 1 WHERE sort_order >= 3;
INSERT INTO order_status (status_name, sort_order, status) VALUES ('Partially Delivered', 3, TRUE);

-- Migration 2's single-value columns can't represent multiple shipments per
-- item - superseded by order_item_shipments below.
ALTER TABLE order_items
    DROP COLUMN shipment_id,
    DROP COLUMN invoice_number;

ALTER TABLE order_items
    ADD COLUMN delivered_quantity INTEGER NOT NULL DEFAULT 0,
    ADD CONSTRAINT ck_order_items_delivered_within_ordered
        CHECK (delivered_quantity >= 0 AND delivered_quantity <= quantity);

CREATE TABLE order_item_shipments (
    id                  SERIAL PRIMARY KEY,
    order_item_id       INTEGER NOT NULL REFERENCES order_items(id) ON DELETE CASCADE,
    flyer_reference_id  VARCHAR(100) NOT NULL,
    tracking_id         VARCHAR(100) NOT NULL,
    invoice_number      VARCHAR(100),
    delivered_quantity  INTEGER NOT NULL,
    delivered_date      DATE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT ck_order_item_shipments_qty_positive CHECK (delivered_quantity > 0),
    -- The actual idempotency guard: this is the flyer's own per-row
    -- reference id, so the same flyer row can never be applied twice.
    CONSTRAINT uq_order_item_shipments_flyer_reference UNIQUE (flyer_reference_id)
);

CREATE INDEX ix_order_item_shipments_order_item_id ON order_item_shipments(order_item_id);
CREATE INDEX ix_order_item_shipments_tracking_id   ON order_item_shipments(tracking_id);

-- ----------------------------------------------------------------------------
-- Trigger: keep order_items.delivered_quantity and item_status_id in sync
-- with order_item_shipments, automatically, regardless of what inserts into
-- it (the eventual flyer importer, a manual correction, anything).
-- ----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION fn_sync_order_item_delivery() RETURNS TRIGGER AS $$
DECLARE
    v_order_item_id  INTEGER := COALESCE(NEW.order_item_id, OLD.order_item_id);
    v_delivered      INTEGER;
    v_ordered        INTEGER;
    v_partial_id     INTEGER;
    v_delivered_id   INTEGER;
BEGIN
    SELECT COALESCE(SUM(delivered_quantity), 0) INTO v_delivered
      FROM order_item_shipments WHERE order_item_id = v_order_item_id;

    SELECT quantity INTO v_ordered FROM order_items WHERE id = v_order_item_id;

    SELECT status_id INTO v_partial_id   FROM order_status WHERE status_name = 'Partially Delivered';
    SELECT status_id INTO v_delivered_id FROM order_status WHERE status_name = 'Delivered';

    UPDATE order_items
       SET delivered_quantity = v_delivered,
           item_status_id = CASE
               WHEN v_delivered >= v_ordered THEN v_delivered_id
               WHEN v_delivered > 0          THEN v_partial_id
               ELSE item_status_id  -- nothing delivered yet: leave status as-is
           END
     WHERE id = v_order_item_id;

    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_sync_order_item_delivery
AFTER INSERT OR UPDATE OR DELETE ON order_item_shipments
FOR EACH ROW EXECUTE FUNCTION fn_sync_order_item_delivery();

-- ----------------------------------------------------------------------------
-- Validation gate
-- ----------------------------------------------------------------------------

DO $$
DECLARE
    total_items    BIGINT;
    bad_delivered  BIGINT;
    has_partial    BOOLEAN;
BEGIN
    SELECT COUNT(*) INTO total_items FROM order_items;
    SELECT COUNT(*) INTO bad_delivered FROM order_items
     WHERE delivered_quantity < 0 OR delivered_quantity > quantity;
    SELECT EXISTS(SELECT 1 FROM order_status WHERE status_name = 'Partially Delivered') INTO has_partial;

    IF bad_delivered <> 0 THEN
        RAISE EXCEPTION 'delivered_quantity out of range on % of % order_items rows', bad_delivered, total_items;
    END IF;

    IF NOT has_partial THEN
        RAISE EXCEPTION '"Partially Delivered" status was not created';
    END IF;

    RAISE NOTICE 'Validation passed: % order_items rows, all delivered_quantity=0 (no flyer imported yet), Partially Delivered status exists', total_items;
END $$;

COMMIT;


-- ----------------------------------------------------------------------------
-- Example: a 10-unit line, delivered in two batches days apart, plus a
-- rejected duplicate flyer row proving the idempotency guard works.
-- ----------------------------------------------------------------------------

BEGIN;

INSERT INTO orders (
    order_id, order_date, order_source, total_amount, pincode, remarks,
    platform_id, order_status_id, customer_type_id, ordered_by, created_by
) VALUES (
    'ORD-DEMO-9003', CURRENT_DATE - 3, 'Manual', 150000.00, '122016',
    'Partial-delivery demo: 10 units, delivered in two flyer batches',
    1, 2, 2, 1, 1  -- order_status_id 2 = Confirmed
);

INSERT INTO order_items (order_id, variant_id, quantity, unit_price, line_total, item_status_id)
VALUES ('ORD-DEMO-9003', 1, 10, 15000.00, 150000.00, 2);  -- Confirmed, nothing delivered yet

-- Flyer 1, three days ago: 4 of 10 units delivered.
INSERT INTO order_item_shipments (order_item_id, flyer_reference_id, tracking_id, invoice_number, delivered_quantity, delivered_date)
SELECT id, 'FKREF-DEMO-0001', 'FMPC0001TRK', 'INV-D0001', 4, CURRENT_DATE - 3
  FROM order_items WHERE order_id = 'ORD-DEMO-9003';
-- (trigger fires: delivered_quantity -> 4, status -> Partially Delivered)

-- Flyer 2, today: the remaining 6 of 10 units delivered.
INSERT INTO order_item_shipments (order_item_id, flyer_reference_id, tracking_id, invoice_number, delivered_quantity, delivered_date)
SELECT id, 'FKREF-DEMO-0002', 'FMPC0002TRK', 'INV-D0002', 6, CURRENT_DATE
  FROM order_items WHERE order_id = 'ORD-DEMO-9003';
-- (trigger fires again: delivered_quantity -> 10, status -> Delivered)

COMMIT;

-- Re-uploading flyer 1 (same reference id, e.g. an overlapping file) must be rejected:
BEGIN;
INSERT INTO order_item_shipments (order_item_id, flyer_reference_id, tracking_id, invoice_number, delivered_quantity, delivered_date)
SELECT id, 'FKREF-DEMO-0001', 'FMPC0001TRK', 'INV-D0001', 4, CURRENT_DATE - 3
  FROM order_items WHERE order_id = 'ORD-DEMO-9003';
COMMIT;
