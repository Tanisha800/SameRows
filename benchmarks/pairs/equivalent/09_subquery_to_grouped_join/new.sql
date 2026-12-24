-- Equivalent: One group per customer; LEFT JOIN keeps customers without orders as NULL.
SELECT c.id, s.spent
FROM customers c
LEFT JOIN (
    SELECT customer_id, SUM(total) AS spent
    FROM orders
    GROUP BY customer_id
) s ON s.customer_id = c.id;
