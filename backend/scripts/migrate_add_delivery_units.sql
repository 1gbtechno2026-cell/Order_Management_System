-- Records exactly which of an order's individual units (each identified by its own
-- Tracking ID or Invoice No, per Flipkart's model - qty=8 means 8 distinct pairs) have been
-- confirmed delivered by a flyer upload. Persisted so a second/third flyer file for the same
-- order - which is completely normal ("4 of 8 pieces in this file, the other 4 next week") -
-- accumulates onto what an earlier flyer already confirmed, instead of losing it.
-- Delivered Qty for an order is COUNT(*) from this table, capped at the order's own quantity.
BEGIN;

CREATE TABLE IF NOT EXISTS order_delivery_unit (
    unit_id        SERIAL PRIMARY KEY,
    ordering_id    INTEGER NOT NULL REFERENCES ordering_data(ordering_id) ON DELETE CASCADE,
    ref_token      VARCHAR(100) NOT NULL,
    delivered_date DATE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (ordering_id, ref_token)
);

CREATE INDEX IF NOT EXISTS ix_order_delivery_unit_ordering_id ON order_delivery_unit(ordering_id);

COMMIT;
