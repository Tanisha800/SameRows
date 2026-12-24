-- Equivalent: order_items.product_id is NOT NULL, so NOT IN has no NULL problem here.
SELECT p.id, p.name
FROM products p
WHERE NOT EXISTS (SELECT 1 FROM order_items i WHERE i.product_id = p.id);
