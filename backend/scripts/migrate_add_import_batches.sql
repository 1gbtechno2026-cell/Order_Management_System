-- Remembers which uploaded Excel file each order came from, so a summary can be produced for
-- just "the file I uploaded" (not the whole month). Additive only: nothing existing is
-- changed; orders entered by hand simply have import_batch_id = NULL.
BEGIN;

CREATE TABLE IF NOT EXISTS order_import_batch (
    batch_id      SERIAL PRIMARY KEY,
    file_name     VARCHAR(255) NOT NULL,
    order_source  VARCHAR(12)  NOT NULL DEFAULT 'Manual',
    row_count     INTEGER      NOT NULL DEFAULT 0,
    uploaded_by   INTEGER      REFERENCES users(user_id),
    uploaded_at   TIMESTAMPTZ  NOT NULL DEFAULT now()
);

ALTER TABLE ordering_data
    ADD COLUMN IF NOT EXISTS import_batch_id INTEGER
        REFERENCES order_import_batch(batch_id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS ix_ordering_data_import_batch_id ON ordering_data(import_batch_id);

COMMIT;
