-- Switch card identification from the last 4 digits to the last 5 - with hundreds of virtual
-- child cards under one parent (some banks have 1,000+), a 4-digit tail (10,000 possibilities)
-- collides between two different real cards far more often than a 5-digit one (100,000
-- possibilities) does. The actual backfill (decrypting existing card numbers, and pulling a
-- last-5 out of cards that were only ever given as a partially-masked label) is done in
-- Python - see the one-off script run alongside this migration - since it needs the
-- encryption key, not just SQL.
ALTER TABLE payment_card RENAME COLUMN card_last4 TO card_last5;
ALTER TABLE payment_card ALTER COLUMN card_last5 TYPE VARCHAR(5);
