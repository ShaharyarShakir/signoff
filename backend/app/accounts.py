"""Create a staff account, or give it a new password. Run on the laptop, by the owner:

uv run --env-file .env python -m app.accounts ana@example.com --shop kettle-and-co
uv run --env-file .env python -m app.accounts me@example.com --platform

It asks for the password. There is no sign-up and no password reset on the site.
"""

import argparse
from getpass import getpass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import passwords
from app.db import admin_engine
from app.models import LoginSession, Shop, User

MIN_LENGTH = 12
MAX_LENGTH = 200  # as in LoginRequest


def save_account(email: str, password: str, shop_id: str | None) -> None:
    """Without a shop, it is a platform admin. An existing account is changed."""
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise ValueError(f"The password needs {MIN_LENGTH} to {MAX_LENGTH} characters.")
    email = email.strip().lower()
    with Session(admin_engine()) as session, session.begin():
        if shop_id is not None and session.get(Shop, shop_id) is None:
            raise ValueError(f"There is no shop {shop_id}.")
        user = session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email)
            session.add(user)
        user.password_hash = passwords.hash(password)
        user.role = "platform_admin" if shop_id is None else "shop_admin"
        user.shop_id = shop_id
        session.flush()
        # Whoever is signed in with the old password or role has to sign in again.
        session.execute(delete(LoginSession).where(LoginSession.user_id == user.id))


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or change a staff account")
    parser.add_argument("email")
    role = parser.add_mutually_exclusive_group(required=True)
    role.add_argument("--shop", help="the id of the shop, for a shop admin")
    role.add_argument("--platform", action="store_true", help="for the platform admin")
    options = parser.parse_args()

    print("Database:", admin_engine().url.host)
    password = getpass("Password: ")
    if password != getpass("The same password again: "):
        raise SystemExit("The passwords differ. Nothing was changed.")
    try:
        save_account(options.email, password, options.shop)
    except ValueError as error:
        raise SystemExit(f"{error} Nothing was changed.") from None
    print("Saved", options.email)


if __name__ == "__main__":
    main()
