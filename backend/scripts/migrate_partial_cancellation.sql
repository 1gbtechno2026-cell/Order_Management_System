-- ============================================================================
-- Migration 4 (follow-up to migrate_order_line_items.sql): support splitting an
-- order_items line for a partial cancellation.
--
-- The real conflict this solves: order_items has UNIQUE(order_id, variant_id) -
-- deliberately added so the same product can never appear as two separate lines
-- on one order. Splitting a line for a partial cancellation legitimately needs
-- exactly that: the original line (now fewer units) PLUS a new line for the
-- cancelled units, same order_id + variant_id on both.
--
-- Fix: add parent_item_id (self-FK) marking a split-off row's origin, and
-- replace the plain UNIQUE constraint with a PARTIAL unique index that only
-- applies to "root" lines (parent_item_id IS NULL). This keeps the original
-- guarantee - at most one *root* line per order+variant - while allowing any
-- number of split-off descendants for that same variant. A hardcoded
-- "WHERE item_status_id <> <cancelled id>" partial index was considered and
-- rejected: it would silently stop enforcing uniqueness if that status row
-- were ever recreated with a different id, and doesn't extend to Returned or
-- any future terminal status without another migration.
-- ============================================================================

BEGIN;

ALTER TABLE order_items
    ADD COLUMN parent_item_id INTEGER REFERENCES order_items(id) ON DELETE CASCADE;

ALTER TABLE order_items DROP CONSTRAINT uq_order_items_order_variant;

CREATE UNIQUE INDEX uq_order_items_order_variant_root
    ON order_items (order_id, variant_id)
    WHERE parent_item_id IS NULL;

CREATE INDEX ix_order_items_parent_item_id ON order_items(parent_item_id);

DO $$
DECLARE
    total_items BIGINT;
    root_items  BIGINT;
BEGIN
    SELECT COUNT(*) INTO total_items FROM order_items;
    SELECT COUNT(*) INTO root_items FROM order_items WHERE parent_item_id IS NULL;
    IF root_items <> total_items THEN
        RAISE EXCEPTION 'Expected every existing row to be a root line: % of % are not', total_items - root_items, total_items;
    END IF;
    RAISE NOTICE 'Validation passed: % order_items rows, all roots (no split lines exist yet)', total_items;
END $$;

COMMIT;
