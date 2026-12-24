-- Planted mistake: In WHERE, the filter removes customers without a paid order.
SELECT c.id, o.total
FROM customers c
LEFT JOIN orders o ON o.customer_id = c.id
WHERE o.status = 'paid';
