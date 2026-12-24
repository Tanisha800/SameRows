-- Planted mistake: An order of exactly 100 is now included.
SELECT id, total
FROM orders
WHERE total >= 100;
