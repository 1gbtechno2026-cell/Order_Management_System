-- Lets each of your own business entities (Company) record its own GST number - needed
-- since a business can hold multiple GST registrations, even within the same state, each
-- under a different company name. Additive only: nullable, existing rows unaffected.
BEGIN;

ALTER TABLE company
    ADD COLUMN IF NOT EXISTS gst_no VARCHAR(20);

-- A real GSTIN is unique per legal entity+state - catches an accidental duplicate entry
-- the same way billing_party.gst_no already does. Partial index so multiple companies can
-- still share a NULL (not yet recorded) GST No without tripping uniqueness.
CREATE UNIQUE INDEX IF NOT EXISTS ux_company_gst_no ON company (gst_no) WHERE gst_no IS NOT NULL;

COMMIT;
