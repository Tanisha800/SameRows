-- Small shop schema used by the checker's tests and by the benchmark pairs.
-- Several columns are nullable on purpose: NULL handling is where rewrites often go wrong.

CREATE TABLE customers (
    id     integer PRIMARY KEY,
    email  text UNIQUE,
    city   text
);

CREATE TABLE products (
    id        integer PRIMARY KEY,
    name      text NOT NULL,
    category  text,
    price     numeric(10, 2) NOT NULL CHECK (price >= 0)
);

CREATE TABLE orders (
    id           integer PRIMARY KEY,
    customer_id  integer REFERENCES customers (id),  -- NULL means a guest order
    status       text NOT NULL CHECK (status IN ('pending', 'paid', 'cancelled')),
    ordered_on   date NOT NULL,
    total        numeric(10, 2)
);

CREATE TABLE order_items (
    order_id    integer NOT NULL REFERENCES orders (id),
    product_id  integer NOT NULL REFERENCES products (id),
    quantity    integer NOT NULL CHECK (quantity > 0),
    discount    numeric(4, 2),
    PRIMARY KEY (order_id, product_id)
);
