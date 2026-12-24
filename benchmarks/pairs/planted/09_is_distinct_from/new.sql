-- Planted mistake: <> is not true for a NULL city, so those customers disappear.
SELECT id
FROM customers
WHERE city <> 'Pune';
