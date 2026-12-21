-- A single product on a single order can be only partly Delivered this month - e.g. 5
-- units ordered, 3 already Delivered and 2 still Intransit, or 1 of them Cancelled. Until
-- now ordering_data was UNIQUE(order_id, variant_id), so that split had nowhere to go: one
-- row, one status, one quantity. This relaxes the key to UNIQUE(order_id, variant_id,
-- order_status_id) - one row per product PER STATUS on an order, so a split becomes two or
-- three rows (same order_id + variant_id, different order_status_id) instead of one. The
-- exact same order_id + variant_id + status is still rejected as a genuine duplicate.
--
-- See app/services/excel_status_import.py for the import that creates/updates these split
-- rows from a Delivered Qty / Cancelled Qty / Intransit Qty upload, and
-- app/models/lookups.py's seeded "Intransit" status.

ALTER TABLE ordering_data DROP CONSTRAINT IF EXISTS uq_ordering_data_order_variant;
ALTER TABLE ordering_data ADD CONSTRAINT uq_ordering_data_order_variant_status UNIQUE (order_id, variant_id, order_status_id);
