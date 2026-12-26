"""Which shop a request belongs to. Everything the app stores belongs to one shop."""

from uuid import UUID

KETTLE = "kettle-and-co"
FERN = "fern-and-field"


def current_shop() -> str:
    """The shop of this request, decided by the server.

    Until there are logins and site keys, every request belongs to the first demo shop.
    Never take the shop from the request body or from the model.
    """
    return KETTLE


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
