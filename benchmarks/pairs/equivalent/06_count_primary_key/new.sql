-- Equivalent: A primary key is never NULL, so COUNT(id) counts every row.
SELECT status, COUNT(id) AS order_count
FROM orders
GROUP BY status;
