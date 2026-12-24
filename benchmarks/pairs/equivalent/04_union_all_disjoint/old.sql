SELECT id, status FROM orders WHERE status = 'paid'
UNION
SELECT id, status FROM orders WHERE status = 'pending';
