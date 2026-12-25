"""Reset the demo orders. Create the tables first: uv run alembic upgrade head

uv run python -m app.seed
"""

from sqlalchemy import delete, func
from sqlalchemy.orm import Session

from app.db import engine
from app.models import Order, RefundRequest

# id, email, item, total in cents, sale item, status, delivered N days ago
ORDERS = [
    (1001, "ana@example.com", "Electric kettle", 4500, False, "delivered", 10),
    (1002, "ben@example.com", "Pan set", 8000, False, "delivered", 45),
    (1003, "cam@example.com", "Sale mug", 800, True, "delivered", 5),
    (1004, "dee@example.com", "Toaster", 6000, False, "shipped", None),
    (1005, "eli@example.com", "Knife block", 5500, False, "refunded", None),
]


def seed() -> None:
    # One transaction: if anything fails, the old orders stay.
    with Session(engine()) as session, session.begin():
        # Refund requests point at orders, so they go first.
        session.execute(delete(RefundRequest))
        session.execute(delete(Order))
        for id_, email, item, total_cents, is_sale_item, status, days_ago in ORDERS:
            session.add(
                Order(
                    id=id_,
                    email=email,
                    item=item,
                    total_cents=total_cents,
                    is_sale_item=is_sale_item,
                    status=status,
                    # The database's date, not the laptop's.
                    delivered_on=None
                    if days_ago is None
                    else func.current_date() - days_ago,
                )
            )


if __name__ == "__main__":
    seed()
    print(f"Seeded {len(ORDERS)} orders")
