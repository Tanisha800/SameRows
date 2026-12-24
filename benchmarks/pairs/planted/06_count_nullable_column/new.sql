-- Planted mistake: COUNT(customer_id) skips guest orders, where customer_id is NULL.
SELECT status, COUNT(customer_id) AS order_count
FROM orders
GROUP BY status;
