"""Create the schema and reset the demo orders: uv run python -m app.seed"""

from pathlib import Path

import psycopg

from app.config import database_url

# id, email, item, total in cents, sale item, status, delivered N days ago
ORDERS = [
    (1001, "ana@example.com", "Electric kettle", 4500, False, "delivered", 10),
    (1002, "ben@example.com", "Pan set", 8000, False, "delivered", 45),
    (1003, "cam@example.com", "Sale mug", 800, True, "delivered", 5),
    (1004, "dee@example.com", "Toaster", 6000, False, "shipped", None),
    (1005, "eli@example.com", "Knife block", 5500, False, "refunded", None),
]


def seed() -> None:
    schema = Path(__file__).with_name("schema.sql").read_text()
    # One transaction: if anything fails, the old orders stay.
    with psycopg.connect(database_url()) as conn:
        conn.execute(schema)
        conn.execute("DELETE FROM orders")
        with conn.cursor() as cur:
            # current_date - NULL is NULL, so undelivered orders get no date.
            cur.executemany(
                """
                INSERT INTO orders
                    (id, email, item, total_cents, is_sale_item, status, delivered_on)
                VALUES (%s, %s, %s, %s, %s, %s, current_date - %s::integer)
                """,
                ORDERS,
            )


if __name__ == "__main__":
    seed()
    print(f"Seeded {len(ORDERS)} orders")
