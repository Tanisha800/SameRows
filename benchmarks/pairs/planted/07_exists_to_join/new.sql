-- Planted mistake: The join repeats a customer once per paid order.
SELECT c.id
FROM customers c
JOIN orders o ON o.customer_id = c.id
WHERE o.status = 'paid';
