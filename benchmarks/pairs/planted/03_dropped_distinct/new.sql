-- Planted mistake: Several customers can live in one city, so DISTINCT was needed.
SELECT city
FROM customers
WHERE city IS NOT NULL;
