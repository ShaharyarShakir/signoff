"""Signed-in customers of a shop's site.

The shop's server signs a short-lived token (a JWT, HS256) with the shop's secret, and
the widget sends it with each message. It has sub (the customer), shop, iat and exp.
The demo orders have no customer id, so there sub is the email address of the order.

The secret is stored encrypted with the key in SHOP_SECRETS_KEY. Without that key the
app runs, but no token is accepted. Never log a token or a secret.
"""

import logging
import os
import secrets
from typing import Annotated

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, Header, HTTPException
from sqlalchemy import select, update

from app.db import shop_session
from app.models import WidgetSettings
from app.shops import SiteKey, current_shop

MAX_LIFETIME = 15 * 60  # seconds from iat to exp
CLOCK_SKEW = 30  # seconds that the shop's clock may differ from ours
MAX_CUSTOMER_LENGTH = 254  # the longest email address
BAD_TOKEN = "The customer token is not valid."

logger = logging.getLogger(__name__)


def cipher() -> Fernet | None:
    key = os.environ.get("SHOP_SECRETS_KEY")
    if not key:
        logger.warning("SHOP_SECRETS_KEY is not set: customers cannot sign in")
        return None
    try:
        return Fernet(key)
    except ValueError:
        logger.error("SHOP_SECRETS_KEY is not a Fernet key: customers cannot sign in")
        return None


def new_secret(shop_id: str) -> str | None:
    """Replace the shop's secret. The old one stops working at once. None without a key."""
    fernet = cipher()
    if fernet is None:
        return None
    secret = secrets.token_urlsafe(32)
    with shop_session(shop_id) as session:
        session.execute(
            update(WidgetSettings)
            .where(WidgetSettings.shop_id == shop_id)
            .values(customer_token_secret=fernet.encrypt(secret.encode()).decode())
        )
    return secret


def stored_secret(shop_id: str) -> str | None:
    fernet = cipher()
    if fernet is None:
        return None
    with shop_session(shop_id) as session:
        encrypted = session.scalar(
            select(WidgetSettings.customer_token_secret).where(
                WidgetSettings.shop_id == shop_id
            )
        )
    if encrypted is None:
        return None
    try:
        return fernet.decrypt(encrypted.encode()).decode()
    except InvalidToken:
        logger.error("A shop secret cannot be decrypted: was SHOP_SECRETS_KEY changed?")
        return None


def customer_of(token: str, shop_id: str) -> str | None:
    """The customer of a valid token of this shop, else None."""
    secret = stored_secret(shop_id)
    if secret is None:
        return None
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],  # fixed here: the token cannot choose, "none" neither
            leeway=CLOCK_SKEW,
            options={"require": ["sub", "shop", "iat", "exp"]},
        )
        lifetime = claims["exp"] - claims["iat"]  # TypeError for text
    except jwt.PyJWTError, TypeError:
        return None
    customer = claims["sub"]  # PyJWT checks that it is text
    if claims["shop"] != shop_id or not 0 < lifetime <= MAX_LIFETIME:
        return None
    if not (0 < len(customer) <= MAX_CUSTOMER_LENGTH and customer.isprintable()):
        return None
    return customer


def current_customer(
    shop_id: Annotated[str, Depends(current_shop)],
    site_key: SiteKey = None,
    authorization: Annotated[str | None, Header()] = None,
) -> str | None:
    """The signed-in customer, or None without a token. A bad token is refused, so a
    chat never goes on without the customer that it was meant for."""
    if authorization is None:
        return None
    scheme, _, token = authorization.partition(" ")
    if site_key is not None and scheme.lower() == "bearer":
        if customer := customer_of(token, shop_id):
            return customer
    raise HTTPException(401, BAD_TOKEN)
