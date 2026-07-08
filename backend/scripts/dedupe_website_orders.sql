-- One-time cleanup: collapse the duplicate website orders created by the
-- webhook-vs-browser race (see the razorpay_order_uidx_001 migration + the fix on
-- branch fix/duplicate-orders).
--
-- For each Razorpay order that has TWO order rows — one flagged "Website order —
-- details pending" placeholder (webhook) + one real order (browser finalize) — this:
--   1. moves the payment row from the placeholder onto the real order
--      (payments.order_id is ON DELETE CASCADE, so it must move BEFORE the delete),
--   2. carries the razorpay_payment_id onto the real order if it was missing,
--   3. deletes the flagged placeholder.
--
-- The 4 LONE webhook orders (genuine UPI leaks with no browser twin) are intentionally
-- left flagged for the team to confirm the product — this script does not touch them.
--
-- Idempotent: re-running is a no-op once no razorpay_order_id has >1 order. A full DB
-- backup of orders/payments/customers was taken before first run.

BEGIN;

CREATE TEMP TABLE dup_map ON COMMIT DROP AS
SELECT ph.id AS placeholder_id, pr.id AS proper_id
FROM orders ph
JOIN orders pr
  ON pr.razorpay_order_id = ph.razorpay_order_id AND pr.id <> ph.id
WHERE ph.razorpay_order_id IN (
    SELECT razorpay_order_id FROM orders
    WHERE razorpay_order_id IS NOT NULL
    GROUP BY razorpay_order_id HAVING count(*) > 1
)
  AND ph.flagged_for_review = true      -- the webhook placeholder
  AND pr.flagged_for_review = false;    -- the real browser order

-- Guard: each placeholder must map to exactly one real order, or we abort untouched.
DO $$
DECLARE ambiguous int;
BEGIN
  SELECT count(*) INTO ambiguous
  FROM (SELECT placeholder_id FROM dup_map GROUP BY placeholder_id HAVING count(*) > 1) x;
  IF ambiguous <> 0 THEN
    RAISE EXCEPTION 'Ambiguous placeholder->proper mapping for % placeholder(s) — aborting', ambiguous;
  END IF;
END $$;

-- 1. Move payments placeholder -> real order (before the cascade delete drops them).
UPDATE payments p
SET order_id = m.proper_id
FROM dup_map m
WHERE p.order_id = m.placeholder_id;

-- 2. Carry the payment id onto the real order if it lacked one (defensive; normally set).
UPDATE orders o
SET razorpay_payment_id = ph.razorpay_payment_id
FROM dup_map m
JOIN orders ph ON ph.id = m.placeholder_id
WHERE o.id = m.proper_id
  AND (o.razorpay_payment_id IS NULL OR o.razorpay_payment_id = '');

-- 3. Delete the flagged placeholders.
DELETE FROM orders o
USING dup_map m
WHERE o.id = m.placeholder_id;

-- Report: rows merged + any remaining duplicate razorpay_order_id (must be 0).
SELECT (SELECT count(*) FROM dup_map) AS pairs_merged,
       (SELECT count(*) FROM (
           SELECT razorpay_order_id FROM orders
           WHERE razorpay_order_id IS NOT NULL
           GROUP BY razorpay_order_id HAVING count(*) > 1
       ) d) AS remaining_duplicates;

COMMIT;
