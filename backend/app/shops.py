"""Which shop a request belongs to. Everything the app stores belongs to one shop."""

import re
from typing import Annotated
from uuid import UUID

from fastapi import Header, HTTPException
from sqlalchemy import select, text

from app.db import engine, shop_session
from app.models import Shop

KETTLE = "kettle-and-co"
FERN = "fern-and-field"
KETTLE_NAME = "Kettle & Co"

SITE_KEY = re.compile(r"pk_[0-9a-f]{32}")
# The public key in the script tag of a shop's site. The public demo sends none.
SiteKey = Annotated[str | None, Header(alias="X-Site-Key")]


def shop_of_site_key(site_key: str) -> str | None:
    if not SITE_KEY.fullmatch(site_key):
        return None
    with engine().connect() as connection:  # the shop is not known yet
        return connection.scalar(
            text("SELECT shop_of_site_key(:key)"), {"key": site_key}
        )


def current_shop(site_key: SiteKey = None) -> str:
    """The shop of this request, decided by the server.

    A widget sends its shop's site key. A request without one is the public demo of the
    first shop. Never take the shop from the request body or from the model.
    """
    if site_key is None:
        return KETTLE
    shop_id = shop_of_site_key(site_key)
    if shop_id is None:
        raise HTTPException(401, "Unknown site key.")
    return shop_id


def shop_name(shop_id: str) -> str:
    if shop_id == KETTLE:  # so the public demo needs no query for it
        return KETTLE_NAME
    with shop_session(shop_id) as session:
        return session.scalar(select(Shop.name).where(Shop.id == shop_id))


# LangGraph saves chats under a thread_id only, so the shop is part of it. A shop id
# has no colon (the database checks that), so the first part is always the shop.


def thread_id(shop_id: str, session_id: UUID | str) -> str:
    return f"{shop_id}:{session_id}"


def split_thread(thread: str) -> tuple[str, str]:
    """The shop id and the session id."""
    shop_id, colon, session_id = thread.partition(":")
    if not (shop_id and colon and session_id):
        raise ValueError("The thread id has no shop")
    return shop_id, session_id
