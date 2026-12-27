"""Staff logins and roles, on a temporary Postgres."""

import re
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app import auth
from app.accounts import save_account
from app.db import admin_engine, engine
from app.main import app
from app.models import LoginSession, RefundRequest, User
from app.seed import seed
from app.shops import FERN, KETTLE

PASSWORD = "correct horse battery"
ACCOUNTS = {
    "kettle@example.com": KETTLE,
    "fern@example.com": FERN,
    "platform@example.com": None,
}
# Every endpoint for staff, also the ones that later steps add.
STAFF_ENDPOINTS = [
    (method.upper(), re.sub(r"{.*?}", str(uuid4()), path))
    for path, methods in app.openapi()["paths"].items()
    if path.startswith(("/shop", "/platform"))
    for method in methods
]


@pytest.fixture(autouse=True)
def empty_limit():
    auth.recent_logins.clear()
    yield
    auth.recent_logins.clear()


@pytest.fixture
def staff(database):
    """The three accounts, and orders with one refund request in each shop."""
    seed()
    for email, shop_id in ACCOUNTS.items():
        save_account(email, PASSWORD, shop_id)
    with Session(admin_engine()) as session, session.begin():
        for shop_id in (KETTLE, FERN):
            session.add(
                RefundRequest(
                    shop_id=shop_id, order_id=1001, session_id=uuid4(), reason=shop_id
                )
            )


def browser() -> TestClient:
    # The cookie is only for HTTPS.
    return TestClient(app, base_url="https://testserver")


def log_in(email: str, password: str = PASSWORD) -> TestClient:
    client = browser()
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return client


# Logins


def test_login_says_who_is_signed_in(staff):
    client = log_in(" Kettle@Example.com ")
    expected = {"email": "kettle@example.com", "role": "shop_admin", "shop_id": KETTLE}
    assert client.get("/auth/me").json() == expected


def test_the_cookie_is_hard_to_steal_and_the_database_has_only_its_hash(staff):
    client = browser()
    body = {"email": "kettle@example.com", "password": PASSWORD}
    response = client.post("/auth/login", json=body)
    cookie = response.headers["set-cookie"]
    for rule in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
        assert rule in cookie
    assert "Domain" not in cookie
    token = client.cookies[auth.COOKIE]
    assert token not in response.text
    with Session(admin_engine()) as session:
        assert session.scalars(select(LoginSession.token_hash)).all() == [auth.hash_token(token)]
        assert PASSWORD not in session.scalars(select(User.password_hash)).first()


@pytest.mark.parametrize(
    ("email", "password"),
    [("kettle@example.com", "wrong"), ("nobody@example.com", PASSWORD), ("' OR 1=1 --", "x")],
)
def test_a_wrong_login_never_says_what_was_wrong(staff, email, password):
    response = browser().post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 401
    assert response.json() == {"detail": "Wrong email or password."}
    assert "set-cookie" not in response.headers


def test_an_unknown_email_costs_a_password_check_too(staff, monkeypatch):
    checked = []
    real = auth.passwords.verify

    class Spy:
        hash = auth.passwords.hash

        def verify(self, password, password_hash):
            checked.append(password_hash)
            return real(password, password_hash)

    monkeypatch.setattr(auth, "passwords", Spy())
    browser().post("/auth/login", json={"email": "nobody@example.com", "password": "x"})
    assert checked == [auth.hash_of_nobody()]


def test_logins_are_limited(staff):
    client = browser()
    body = {"email": "kettle@example.com", "password": "wrong"}
    codes = [client.post("/auth/login", json=body).status_code for _ in range(11)]
    assert codes == [401] * auth.LOGINS_PER_MINUTE + [429]
    # The right password does not get past it.
    assert client.post("/auth/login", json=body | {"password": PASSWORD}).status_code == 429


# The end of a session


def test_logout_ends_the_session_on_the_server(staff):
    client = log_in("kettle@example.com")
    copied = client.cookies[auth.COOKIE]
    assert client.post("/auth/logout").status_code == 204
    assert auth.COOKIE not in client.cookies
    thief = browser()
    thief.cookies.set(auth.COOKIE, copied)
    assert thief.get("/auth/me").status_code == 401


def test_logout_without_a_login_is_fine(staff):
    assert browser().post("/auth/logout").status_code == 204


def test_an_old_session_ends_and_the_next_login_deletes_it(staff):
    client = log_in("kettle@example.com")
    with admin_engine().begin() as connection:
        connection.execute(text("UPDATE login_sessions SET expires_at = now()"))
    assert client.get("/auth/me").status_code == 401
    log_in("fern@example.com")
    with Session(admin_engine()) as session:
        assert len(session.scalars(select(LoginSession)).all()) == 1


def test_a_changed_account_has_to_sign_in_again(staff):
    client = log_in("kettle@example.com")
    save_account("kettle@example.com", "another long password", FERN)
    assert client.get("/auth/me").status_code == 401
    body = {"email": "kettle@example.com", "password": PASSWORD}
    assert browser().post("/auth/login", json=body).status_code == 401
    with Session(admin_engine()) as session:
        assert len(session.scalars(select(User)).all()) == len(ACCOUNTS)  # changed, not added


@pytest.mark.parametrize(
    ("password", "shop_id"), [("too short", KETTLE), ("x" * 201, KETTLE), (PASSWORD, "no-shop")]
)
def test_a_bad_account_is_not_saved(database, password, shop_id):
    with pytest.raises(ValueError):
        save_account("a@example.com", password, shop_id)
    with Session(admin_engine()) as session:
        assert session.scalars(select(User)).all() == []


# Roles


def test_there_are_endpoints_for_both_roles():
    paths = [path for _, path in STAFF_ENDPOINTS]
    assert any(p.startswith("/shop/") for p in paths)
    assert any(p.startswith("/platform/") for p in paths)


@pytest.mark.parametrize(("method", "path"), STAFF_ENDPOINTS)
def test_every_staff_endpoint_needs_the_right_role(staff, method, path):
    assert browser().request(method, path).status_code == 401
    forged = browser()
    forged.cookies.set(auth.COOKIE, "made-up")
    assert forged.request(method, path).status_code == 401
    wrong = "platform@example.com" if path.startswith("/shop") else "kettle@example.com"
    assert log_in(wrong).request(method, path).status_code == 403


@pytest.mark.parametrize("email", ["kettle@example.com", "fern@example.com"])
def test_a_shop_admin_sees_only_the_own_shop(staff, email):
    shop_id = ACCOUNTS[email]
    other = FERN if shop_id == KETTLE else KETTLE
    # The request asks for the other shop in every way it can.
    response = log_in(email).get(
        f"/shop/refund-requests?shop_id={other}", headers={"X-Shop-Id": other}
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert [r["reason"] for r in response.json()] == [shop_id]


def test_requests_that_wait_come_first(staff):
    with Session(admin_engine()) as session, session.begin():
        for order_id, status in ((1003, "rejected"), (1002, "approved"), (1004, "pending")):
            session.add(
                RefundRequest(
                    shop_id=KETTLE, order_id=order_id, session_id=uuid4(), reason="", status=status
                )
            )
    found = log_in("kettle@example.com").get("/shop/refund-requests").json()
    assert [(r["order_id"], r["status"]) for r in found] == [
        (1001, "pending"),
        (1004, "pending"),
        (1002, "approved"),
        (1003, "rejected"),
    ]


def test_the_platform_admin_sees_all_shops(staff):
    response = log_in("platform@example.com").get("/platform/shops")
    assert [s["id"] for s in response.json()] == [FERN, KETTLE]


# The database


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT * FROM users",
        "SELECT * FROM login_sessions",
        "UPDATE users SET role = 'platform_admin'",
        "INSERT INTO login_sessions SELECT 'x', id, now() FROM users",
    ],
)
def test_the_app_cannot_touch_the_accounts_directly(staff, statement):
    with pytest.raises(ProgrammingError, match="permission denied"):
        with engine().begin() as connection:
            connection.execute(text(statement))


def test_only_the_app_may_run_the_functions(staff):
    query = text(
        "SELECT p.proname, p.proacl::text FROM pg_proc p"
        " WHERE p.prosecdef AND p.pronamespace = 'public'::regnamespace"
    )
    with admin_engine().connect() as connection:
        functions = dict(connection.execute(query).all())
    # A trigger runs this one. Nobody may call it, the app neither.
    trigger_rights = functions.pop("delete_document_chunks")
    assert "signoff_app" not in trigger_rights
    assert not re.search(r"[{,]=X", trigger_rights)
    names = {"find_login", "start_session", "find_session", "end_session", "all_shops"}
    assert functions.keys() == names | {"shop_of_site_key"}
    for rights in functions.values():
        assert "signoff_app=X" in rights
        assert not re.search(r"[{,]=X", rights)  # an empty name means everyone
