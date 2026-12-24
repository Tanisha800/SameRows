-- Planted mistake: UNION ALL keeps duplicates that UNION removes.
SELECT city AS label FROM customers
UNION ALL
SELECT category AS label FROM products;
