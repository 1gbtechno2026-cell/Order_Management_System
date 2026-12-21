-- Lets an order remember the courier tracking numbers / invoice numbers it was given at
-- import time (your sheets already carry these as space-separated lists in "SHIPMENT ID"
-- and "INVOICES" columns) so a later flyer/tracking upload can match a delivery update back
-- to the right order. Free text, not a foreign key - these are courier-assigned strings,
-- not master data. Additive only: nothing existing changes; every current row gets NULL.
BEGIN;

ALTER TABLE ordering_data
    ADD COLUMN IF NOT EXISTS shipment_refs TEXT,
    ADD COLUMN IF NOT EXISTS invoice_refs TEXT;

COMMENT ON COLUMN ordering_data.shipment_refs IS 'Space/comma-separated courier tracking IDs for this order line (e.g. Flipkart FMPP... numbers), as given at import time.';
COMMENT ON COLUMN ordering_data.invoice_refs IS 'Space/comma-separated invoice numbers for this order line (e.g. Flipkart LIA... numbers), as given at import time.';

COMMIT;
