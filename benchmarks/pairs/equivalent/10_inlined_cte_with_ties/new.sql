-- Equivalent: Inlining the CTE changes nothing; orders on the same day may appear in any order.
SELECT id, ordered_on
FROM orders
WHERE status = 'paid' AND total > 50
ORDER BY ordered_on;
