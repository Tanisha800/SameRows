-- Equivalent: IN and EXISTS both keep each customer at most once; NULLs never match.
SELECT c.id
FROM customers c
WHERE EXISTS (
    SELECT 1 FROM orders o WHERE o.customer_id = c.id AND o.status = 'paid'
);
