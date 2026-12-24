-- Planted mistake: INNER JOIN loses customers who have no orders.
SELECT c.id, o.id AS order_id
FROM customers c
INNER JOIN orders o ON o.customer_id = c.id;
