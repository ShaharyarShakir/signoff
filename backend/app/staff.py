"""The endpoints of the two dashboards.

Each router checks the role for all of its endpoints, so a new one cannot forget it.
An endpoint of a shop takes the shop from StaffShop, never from the request.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text

from app import refunds
from app.auth import platform_admin, staff_shop
from app.db import engine
from app.schemas import RefundRequestOut, ShopOut


def not_stored(response: Response) -> None:
    """Keep these replies out of the caches between the server and the browser."""
    response.headers["Cache-Control"] = "no-store"


shop_router = APIRouter(
    prefix="/shop", dependencies=[Depends(staff_shop), Depends(not_stored)]
)
platform_router = APIRouter(
    prefix="/platform", dependencies=[Depends(platform_admin), Depends(not_stored)]
)
StaffShop = Annotated[str, Depends(staff_shop)]


@shop_router.get("/refund-requests")
def refund_requests(shop_id: StaffShop) -> list[RefundRequestOut]:
    return refunds.all_requests(shop_id)


@platform_router.get("/shops")
def shops() -> list[ShopOut]:
    with engine().connect() as connection:
        rows = connection.execute(text("SELECT id, name FROM all_shops()"))
        return [ShopOut(id=row.id, name=row.name) for row in rows]
