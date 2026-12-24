SELECT id, ordered_on
FROM orders
WHERE status = 'paid' OR status = 'pending';
