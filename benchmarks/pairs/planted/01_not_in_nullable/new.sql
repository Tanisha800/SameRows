-- Planted mistake: NOT IN returns no rows at all as soon as orders.customer_id contains a NULL.
SELECT c.id, c.email
FROM customers c
WHERE c.id NOT IN (SELECT o.customer_id FROM orders o);
