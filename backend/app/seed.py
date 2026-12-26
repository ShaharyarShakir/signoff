"""Reset the demo orders. Create the tables first: uv run alembic upgrade head

uv run python -m app.seed
"""

from sqlalchemy import delete, func
from sqlalchemy.orm import Session

from app.db import admin_engine
from app.models import Order, RefundRequest
from app.shops import FERN, KETTLE

# id, email, item, total in cents, sale item, status, delivered N days ago
ORDERS = {
    KETTLE: [
        (1001, "ana@example.com", "Electric kettle", 4500, False, "delivered", 10),
        (1002, "ben@example.com", "Pan set", 8000, False, "delivered", 45),
        (1003, "cam@example.com", "Sale mug", 800, True, "delivered", 5),
        (1004, "dee@example.com", "Toaster", 6000, False, "shipped", None),
        (1005, "eli@example.com", "Knife block", 5500, False, "refunded", None),
    ],
    # The same order number and customer as above, to show that shops stay apart.
    FERN: [
        (1001, "ana@example.com", "Garden shears", 3200, False, "delivered", 3),
        (2001, "fay@example.com", "Watering can", 2400, False, "delivered", 6),
    ],
}


def seed() -> None:
    # One transaction: if anything fails, the old orders stay.
    with Session(admin_engine()) as session, session.begin():
        # Refund requests point at orders, so they go first.
        session.execute(delete(RefundRequest))
        session.execute(delete(Order))
        for shop_id, orders in ORDERS.items():
            for id_, email, item, total_cents, is_sale_item, status, days_ago in orders:
                session.add(
                    Order(
                        shop_id=shop_id,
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
    print(f"Seeded {sum(map(len, ORDERS.values()))} orders")
