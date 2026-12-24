-- Equivalent: WHERE already removes the rows with no matching order.
SELECT c.id, o.id AS order_id
FROM customers c
INNER JOIN orders o ON o.customer_id = c.id
WHERE o.status = 'paid';
