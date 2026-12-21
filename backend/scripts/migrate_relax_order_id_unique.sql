-- A real order can contain more than one product (e.g. one Order ID with two different
-- phone models/variants). Until now ordering_data.order_id was UNIQUE on its own, so a
-- second line item under the same Order ID was rejected outright - the import had no way
-- to represent it. This relaxes that to UNIQUE(order_id, variant_id): one row per product
-- per order, same Order ID allowed to repeat across different products, but the exact same
-- Order ID + same product combination is still rejected as a genuine duplicate.
--
-- The application's duplicate-detection (app/services/excel_import.py) and every "how many
-- orders" count (app/services/analytics.py, app/routes/dashboard.py) were updated in the same
-- change to count DISTINCT order_id instead of rows, so a multi-item order still counts as
-- exactly one order everywhere it's reported.

ALTER TABLE ordering_data DROP CONSTRAINT IF EXISTS ordering_data_order_id_key;
ALTER TABLE ordering_data ADD CONSTRAINT uq_ordering_data_order_variant UNIQUE (order_id, variant_id);

-- order_id is still searched/filtered on its own everywhere (Orders page search, status
-- import matching, ...) - the compound unique index above already serves those lookups
-- (order_id is its leftmost column), so no separate index is added.
