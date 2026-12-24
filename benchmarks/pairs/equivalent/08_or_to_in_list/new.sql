-- Equivalent: An IN list is shorthand for OR.
SELECT id, ordered_on
FROM orders
WHERE status IN ('paid', 'pending');
