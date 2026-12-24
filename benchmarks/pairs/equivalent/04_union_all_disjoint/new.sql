-- Equivalent: The branches cannot overlap, and id makes each row unique.
SELECT id, status FROM orders WHERE status = 'paid'
UNION ALL
SELECT id, status FROM orders WHERE status = 'pending';
