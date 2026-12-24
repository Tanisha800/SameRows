-- Equivalent: For an INNER JOIN, a filter means the same in ON and in WHERE.
SELECT c.id, o.total
FROM customers c
JOIN orders o ON o.customer_id = c.id
WHERE o.status = 'paid';
