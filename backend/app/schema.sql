-- Document chunks live in "data_chunks", which LlamaIndex creates itself
-- (see app/retrieval.py).

CREATE TABLE IF NOT EXISTS orders (
    id           integer PRIMARY KEY,
    email        text    NOT NULL,
    item         text    NOT NULL,
    total_cents  integer NOT NULL CHECK (total_cents >= 0),
    is_sale_item boolean NOT NULL,
    status       text    NOT NULL CHECK (status IN ('shipped', 'delivered', 'refunded')),
    delivered_on date,
    CHECK (status <> 'delivered' OR delivered_on IS NOT NULL)
);
