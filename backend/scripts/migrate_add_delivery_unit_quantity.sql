-- A single flyer row (one Tracking ID / one Invoice No) does not always mean exactly one
-- physical unit - a shipment of several pieces of the same product can travel under ONE
-- Tracking ID and ONE Invoice No, with its own "Product Quantity" column saying how many.
-- order_delivery_unit previously assumed "1 row = 1 unit" (COUNT(*) against it decided
-- Partially Delivered vs Delivered), which undercounts whenever a flyer row's own quantity
-- is more than 1. This adds that quantity, defaulting existing rows to 1 (the assumption
-- they were always recorded under) so nothing already confirmed changes.
ALTER TABLE order_delivery_unit ADD COLUMN IF NOT EXISTS quantity INTEGER NOT NULL DEFAULT 1;
