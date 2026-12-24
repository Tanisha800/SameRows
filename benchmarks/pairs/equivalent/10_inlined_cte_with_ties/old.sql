WITH paid AS (
    SELECT id, ordered_on, total FROM orders WHERE status = 'paid'
)
SELECT id, ordered_on
FROM paid
WHERE total > 50
ORDER BY ordered_on;
