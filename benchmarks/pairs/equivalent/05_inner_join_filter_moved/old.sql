SELECT c.id, o.total
FROM customers c
JOIN orders o ON o.customer_id = c.id AND o.status = 'paid';
