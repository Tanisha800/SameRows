-- Planted mistake: DESC puts NULLs first by default; the rewrite moves them to the end.
SELECT id, total
FROM orders
ORDER BY total DESC NULLS LAST;
