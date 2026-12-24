SELECT c.id
FROM customers c
WHERE c.id IN (SELECT o.customer_id FROM orders o WHERE o.status = 'paid');
