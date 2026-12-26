"""Staff logins. Customers of a shop do not use this.

A login makes a random token. The browser keeps it in a cookie, and the database keeps
only its hash. Every request looks the session up again, so a logout works at once, and
the role and the shop always come from the database, never from the request.
"""

import hashlib
import secrets
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import text

from app.db import engine
from app.schemas import LoginRequest, StaffOut

SESSION_LENGTH = timedelta(hours=12)
LOGINS_PER_MINUTE = 10

# The browser accepts a __Host- cookie only over HTTPS, and only from this exact host.
COOKIE = "__Host-staff"
COOKIE_RULES = {
    "path": "/",
    "secure": True,
    "httponly": True,  # scripts on the page cannot read it
    "samesite": "strict",  # other sites cannot send requests with it
}

# 19 MB per check, the lower setting that OWASP recommends. The default needs 64 MB,
# and Render's free server has little to spare.
passwords = PasswordHash([Argon2Hasher(time_cost=2, memory_cost=19456, parallelism=1)])
one_check_at_a_time = Lock()

router = APIRouter(prefix="/auth")

recent_logins: deque[float] = deque()
recent_logins_lock = Lock()


def login_limit() -> None:
    """For everyone together: a caller can fake its address, so that is no use here."""
    now = time.monotonic()
    with recent_logins_lock:
        while recent_logins and recent_logins[0] <= now - 60:
            recent_logins.popleft()
        if len(recent_logins) >= LOGINS_PER_MINUTE:
            raise HTTPException(429, "Too many logins. Try again in a minute.")
        recent_logins.append(now)


def hash_token(token: str) -> str:
    # A fast hash is enough: unlike a password, a random token cannot be guessed.
    return hashlib.sha256(token.encode()).hexdigest()


@lru_cache
def hash_of_nobody() -> str:
    return passwords.hash(secrets.token_urlsafe())


def password_is_right(password: str, password_hash: str | None) -> bool:
    """Takes as long for an unknown email, so the time does not tell which ones exist."""
    with one_check_at_a_time:
        right = passwords.verify(password, password_hash or hash_of_nobody())
    return right and password_hash is not None


def signed_in(token: Annotated[str | None, Cookie(alias=COOKIE)] = None) -> StaffOut:
    if token:
        with engine().connect() as connection:
            found = connection.execute(
                text("SELECT email, role, shop_id FROM find_session(:token_hash)"),
                {"token_hash": hash_token(token)},
            ).one_or_none()
        if found:
            return StaffOut(email=found.email, role=found.role, shop_id=found.shop_id)
    raise HTTPException(401, "Sign in first.")


SignedIn = Annotated[StaffOut, Depends(signed_in)]


def staff_shop(staff: SignedIn) -> str:
    """The shop of a shop admin. Nobody else gets past this, the platform admin neither."""
    if staff.role != "shop_admin" or staff.shop_id is None:
        raise HTTPException(403, "Only for the staff of a shop.")
    return staff.shop_id


def platform_admin(staff: SignedIn) -> None:
    if staff.role != "platform_admin":
        raise HTTPException(403, "Only for the platform admin.")


@router.post("/login", dependencies=[Depends(login_limit)])
def login(request: LoginRequest, response: Response) -> StaffOut:
    with engine().connect() as connection:
        user = connection.execute(
            text("SELECT user_id, password_hash FROM find_login(:email)"),
            {"email": request.email.strip().lower()},
        ).one_or_none()
    # The connection is back in the pool: checking the password is slow.
    if not password_is_right(request.password, user and user.password_hash):
        raise HTTPException(401, "Wrong email or password.")

    token = secrets.token_urlsafe(32)
    with engine().begin() as connection:
        connection.execute(
            text("SELECT start_session(:user_id, :token_hash, :expires_at)"),
            {
                "user_id": user.user_id,
                "token_hash": hash_token(token),
                "expires_at": datetime.now(UTC) + SESSION_LENGTH,
            },
        )
    response.set_cookie(
        COOKIE, token, max_age=int(SESSION_LENGTH.total_seconds()), **COOKIE_RULES
    )
    return signed_in(token)


@router.post("/logout", status_code=204)
def logout(
    response: Response, token: Annotated[str | None, Cookie(alias=COOKIE)] = None
) -> None:
    if token:
        with engine().begin() as connection:
            connection.execute(
                text("SELECT end_session(:token_hash)"), {"token_hash": hash_token(token)}
            )
    response.delete_cookie(COOKIE, **COOKIE_RULES)


@router.get("/me")
def me(staff: SignedIn, response: Response) -> StaffOut:
    response.headers["Cache-Control"] = "no-store"
    return staff
