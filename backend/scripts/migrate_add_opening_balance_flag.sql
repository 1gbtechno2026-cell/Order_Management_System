-- Lets a deposit be marked as an Opening Balance - the manually-entered starting point for
-- a Company/Bank/Card that has no order/deposit history yet (e.g. onboarding this system, or
-- a brand-new account). It's stored as an ordinary InwardFund row (so it flows through the
-- existing balance math with zero special-casing) - this flag only distinguishes it for
-- display, so it's never confused with a real day-to-day deposit.
ALTER TABLE inward_fund ADD COLUMN IF NOT EXISTS is_opening_balance BOOLEAN NOT NULL DEFAULT FALSE;
