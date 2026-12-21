-- Lets a fund deposit optionally say which specific Payment Card it topped up (e.g. "this
-- RTGS deposit was for ICICI Parent Card XYZ"), not just which Bank - additive, nothing
-- existing changes; every current deposit just has card_id = NULL (bank-level only, as
-- before).
BEGIN;

ALTER TABLE inward_fund
    ADD COLUMN IF NOT EXISTS card_id INTEGER REFERENCES payment_card(card_id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS ix_inward_fund_card_id ON inward_fund(card_id);

COMMIT;
