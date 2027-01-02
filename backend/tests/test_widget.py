"""The chat widget, customer tokens and the widget settings, on a temporary Postgres."""

import logging
import time
from pathlib import Path
from uuid import uuid4

import jwt
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text

from app import auth, chat, customers, refunds
from app.accounts import save_account
from app.db import admin_engine
from app.shops import FERN, KETTLE
from tests.test_auth import PASSWORD, browser, log_in
from tests.test_chat import client
from tests.test_refunds import ask, request_statuses, script, shop  # noqa: F401
from tests.test_tracing import everything, sent  # noqa: F401 (a fixture)

# Fixed by migration 0004.
SITE_KEYS = {
    KETTLE: "pk_6b1f0c5e9a7d4c2f8e3a1d5b7c9f2e40",
    FERN: "pk_d27a4e8130bf4c69a5e17c3f0b92d86a",
}
ANA = "ana@example.com"  # has order 1001 in both shops
BEN_ORDER = 1002  # of Ben, in Kettle


@pytest.fixture
def secrets_of(shop, monkeypatch):  # noqa: F811
    """Both shops have a signing secret, as after a rotation."""
    monkeypatch.setenv("SHOP_SECRETS_KEY", Fernet.generate_key().decode())
    return {shop_id: customers.new_secret(shop_id) for shop_id in (KETTLE, FERN)}


def token(secret: str, sub: str = ANA, shop_id: str = KETTLE, **changes) -> str:
    now = int(time.time())
    claims = {"sub": sub, "shop": shop_id, "iat": now, "exp": now + 600} | changes
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, secret, algorithm="HS256")


def headers(shop_id: str | None = KETTLE, token: str | None = None) -> dict:
    found = {}
    if shop_id:
        found["X-Site-Key"] = SITE_KEYS[shop_id]
    if token:
        found["Authorization"] = f"Bearer {token}"
    return found


def post(headers: dict, session_id: str | None = None, message: str = "hi"):
    body = {"session_id": session_id or str(uuid4()), "message": message}
    return client.post("/chat", json=body, headers=headers)


def lookup(order_id: int, **extra):
    return [("lookup_order", {"order_id": order_id} | extra)]


def tool_results(model) -> list[str]:
    return [m.text for m in model.calls[-1] if m.type == "tool"]


# What a chat may do


def test_a_widget_without_a_customer_has_no_tools(secrets_of, monkeypatch):
    model = script(
        monkeypatch,
        [("lookup_order", {"order_id": 1001, "email": ANA}), ask()],  # called anyway
        "I cannot.",
    )
    response = post(headers())
    assert response.status_code == 200
    assert "refund_request" not in response.text
    assert tool_results(model) == ["There is no such tool."] * 2
    assert request_statuses(admin_engine()) == []
    assert "cannot look up orders" in model.calls[0][0].text


def test_a_customer_cannot_request_a_refund(secrets_of, monkeypatch):
    model = script(monkeypatch, [ask()], "Not here.")
    response = post(headers(token=token(secrets_of[KETTLE])))
    assert response.status_code == 200
    assert tool_results(model) == ["There is no such tool."]
    assert request_statuses(admin_engine()) == []


def test_a_customer_sees_the_own_orders_only(secrets_of, monkeypatch):
    model = script(
        monkeypatch,
        lookup(1001),
        # The model also tries to name the customer.
        lookup(BEN_ORDER, email="ben@example.com", customer="ben@example.com"),
        "Done.",
    )
    assert post(headers(token=token(secrets_of[KETTLE]))).status_code == 200
    own, others = tool_results(model)
    assert "Electric kettle" in own
    assert "cannot be requested in this chat" in own
    assert "can be requested" not in own
    assert others == refunds.NOT_THEIRS


def test_the_token_of_a_shop_reads_only_that_shops_orders(secrets_of, monkeypatch):
    model = script(monkeypatch, lookup(1001), "Done.")
    fern = token(secrets_of[FERN], shop_id=FERN)
    assert post(headers(FERN, fern)).status_code == 200
    assert "Garden shears" in tool_results(model)[0]
    assert "Fern &amp; Field" not in model.calls[0][0].text
    assert "support assistant of Fern & Field" in model.calls[0][0].text


def test_the_public_demo_keeps_both_tools_and_its_name(shop, monkeypatch):  # noqa: F811
    model = script(monkeypatch, [ask()])
    response = post({})
    assert "refund_request" in response.text
    assert "support assistant of Kettle & Co" in model.calls[0][0].text


def test_a_chat_of_one_mode_does_not_reuse_the_graph_of_another(secrets_of, monkeypatch):
    """The demo chat builds its graph first. The widget must not get its tools."""
    model = script(monkeypatch, "Hello.", lookup(1001, email=ANA), "I cannot.")
    assert post({}).status_code == 200
    assert post(headers()).status_code == 200
    assert tool_results(model) == ["There is no such tool."]


# Tokens


def bad_tokens(secrets: dict) -> dict[str, str]:
    now = int(time.time())
    good = secrets[KETTLE]
    claims = {"sub": ANA, "shop": KETTLE, "iat": now, "exp": now + 600}
    return {
        "another shop, its own secret": token(secrets[FERN], shop_id=FERN),
        "names this shop, other secret": token(secrets[FERN]),
        "names another shop, this secret": token(good, shop_id=FERN),
        "wrong secret": token("x" * 43),
        "alg none": jwt.encode(claims, None, algorithm="none"),
        "another algorithm": jwt.encode(claims, good, algorithm="HS512"),
        "no exp": token(good, exp=None),
        "no iat": token(good, iat=None),
        "no sub": token(good, sub=None),
        "no shop": token(good, shop=None),
        "too long a life": token(good, iat=now, exp=now + 901),
        "expired": token(good, iat=now - 600, exp=now - 60),
        "made in the future": token(good, iat=now + 300, exp=now + 900),
        "ends before it starts": token(good, iat=now + 20, exp=now + 10),
        "exp as text": token(good, exp=str(now + 600)),
        "empty sub": token(good, sub=""),
        "sub too long": token(good, sub="a" * 255),
        "sub with a zero byte": token(good, sub="a\0b"),
        "not a token": "nonsense",
    }


def test_bad_tokens_are_refused(secrets_of, monkeypatch):
    model = script(monkeypatch)
    for name, bad in bad_tokens(secrets_of).items():
        response = post(headers(token=bad))
        assert response.status_code == 401, name
        assert response.json() == {"detail": customers.BAD_TOKEN}, name
    assert model.calls == []
    assert len(chat.recent_chats) == 0  # refused before it counts


def test_a_token_of_15_minutes_is_accepted(secrets_of, monkeypatch):
    script(monkeypatch, "Hello.")
    now = int(time.time())
    good = token(secrets_of[KETTLE], iat=now, exp=now + 900)
    assert post(headers(token=good)).status_code == 200


def test_a_token_needs_a_site_key_and_the_bearer_scheme(secrets_of, monkeypatch):
    model = script(monkeypatch)
    good = token(secrets_of[KETTLE])
    assert post(headers(None, good)).status_code == 401
    wrong_scheme = headers() | {"Authorization": f"Basic {good}"}
    assert post(wrong_scheme).status_code == 401
    assert post(headers() | {"Authorization": ""}).status_code == 401
    assert model.calls == []


@pytest.mark.parametrize("key", ["", "nonsense", "pk_" + "0" * 32])
def test_an_unknown_site_key_is_refused(shop, monkeypatch, key):  # noqa: F811
    model = script(monkeypatch)
    assert post({"X-Site-Key": key}).status_code == 401
    assert model.calls == []


def test_an_old_secret_stops_working_after_a_rotation(secrets_of, monkeypatch):
    script(monkeypatch, "Hello.", "Hello.")
    old = token(secrets_of[KETTLE])
    assert post(headers(token=old)).status_code == 200
    new = customers.new_secret(KETTLE)
    assert post(headers(token=old)).status_code == 401
    assert post(headers(token=token(new))).status_code == 200


@pytest.mark.parametrize("key", [None, "not-a-key", "other"])
def test_without_the_right_key_no_customer_signs_in(secrets_of, monkeypatch, key):
    script(monkeypatch, "Hello.")
    good = token(secrets_of[KETTLE])
    if key is None:
        monkeypatch.delenv("SHOP_SECRETS_KEY")
    else:
        monkeypatch.setenv(
            "SHOP_SECRETS_KEY", Fernet.generate_key().decode() if key == "other" else key
        )
    assert post(headers(token=good)).status_code == 401
    assert post(headers()).status_code == 200  # the rest still works


# A chat stays with its customer


@pytest.mark.parametrize(
    ("first", "then"),
    [(None, ANA), (ANA, None), (ANA, "ben@example.com"), ("demo", ANA), (ANA, "demo")],
)
def test_a_chat_that_changes_its_customer_gets_409(secrets_of, monkeypatch, first, then):
    model = script(monkeypatch, "Hello.")

    def who(customer):
        if customer == "demo":
            return {}
        return headers(token=customer and token(secrets_of[KETTLE], sub=customer))

    session = str(uuid4())
    assert post(who(first), session).status_code == 200
    response = post(who(then), session)
    assert response.status_code == 409
    assert "another sign-in" in response.json()["detail"]
    assert len(model.calls) == 1
    assert not chat.running  # the chat is not left busy


def test_a_renewed_token_continues_the_chat(secrets_of, monkeypatch):
    model = script(monkeypatch, "Hello.", "Again.")
    session = str(uuid4())
    now = int(time.time())
    for iat in (now - 100, now):
        renewed = token(secrets_of[KETTLE], iat=iat, exp=iat + 600)
        assert post(headers(token=renewed), session, f"at {iat}").status_code == 200
    assert f"at {now - 100}" in [m.text for m in model.calls[1]]


@pytest.mark.parametrize("shop_id", [KETTLE, FERN])
def test_only_the_demo_shop_lets_a_visitor_decide(shop, shop_id):  # noqa: F811
    """Also if another shop's chat ever had a refund request."""
    session = uuid4()
    request = refunds.request_refund(shop_id, session, 1001, ANA, "Mine")
    body = {"session_id": str(session), "decision": "approve"}
    url = f"/refund-requests/{request.id}/decision"
    response = client.post(url, json=body, headers=headers(FERN))
    assert response.status_code == 404
    assert request_statuses(admin_engine()) == ["pending"]


# Limits and origins


def test_one_shop_cannot_use_up_the_limit_of_the_others(secrets_of, monkeypatch):
    script(monkeypatch, *["ok"] * chat.CHATS_PER_MINUTE)
    for _ in range(chat.CHATS_PER_SHOP_PER_MINUTE):
        assert post(headers(FERN)).status_code == 200
    assert post(headers(FERN)).status_code == 429
    assert post(headers(KETTLE)).status_code == 200


def test_all_shops_together_have_a_limit_too(shop, monkeypatch):  # noqa: F811
    script(monkeypatch, "ok")
    now = time.monotonic()
    chat.recent_chats.extend([(now, "other")] * (chat.CHATS_PER_MINUTE - 1))
    assert post(headers(FERN)).status_code == 200
    assert post(headers(KETTLE)).status_code == 429


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        ("http://localhost:8000", 200),  # the widget's iframe
        ("http://localhost:5173", 200),  # the demo page
        ("https://signoff-demo.netlify.app", 403),  # a shop's page itself
        ("https://evil.example", 403),
        ("http://localhost:8001", 403),
        ("null", 403),
    ],
)
def test_the_chat_accepts_only_the_iframe_and_the_demo(shop, monkeypatch, origin, status):  # noqa: F811
    script(monkeypatch, "Hello.")
    monkeypatch.delenv("FRONTEND_ORIGIN", raising=False)
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    assert post(headers() | {"Origin": origin}).status_code == status


def test_on_render_the_iframe_has_renders_address(shop, monkeypatch):  # noqa: F811
    script(monkeypatch, "Hello.")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://api.example.onrender.com")
    origin = {"Origin": "https://api.example.onrender.com"}
    assert post(headers() | origin).status_code == 200
    assert post(headers() | {"Origin": "http://localhost:8000"}).status_code == 403


# The page and the script


def set_domains(shop_id: str, domains: list[str]) -> None:
    with admin_engine().begin() as connection:
        connection.execute(
            text("UPDATE widget_settings SET allowed_domains = :d WHERE shop_id = :s"),
            {"d": domains, "s": shop_id},
        )


@pytest.mark.parametrize(
    ("domains", "policy"),
    [
        ([], "frame-ancestors 'none'"),
        (["https://a.example"], "frame-ancestors https://a.example"),
        (
            ["https://a.example", "http://localhost:8001"],
            "frame-ancestors https://a.example http://localhost:8001",
        ),
    ],
)
def test_frame_ancestors_lists_exactly_the_shops_domains(shop, domains, policy):  # noqa: F811
    set_domains(KETTLE, domains)
    set_domains(FERN, ["https://fern.example"])
    response = client.get("/widget", params={"site_key": SITE_KEYS[KETTLE]})
    assert response.status_code == 200
    assert response.headers["content-security-policy"] == policy
    assert response.headers["cache-control"] == "no-store"
    assert "x-frame-options" not in response.headers
    assert f'data-allowed-domains="{" ".join(domains)}"' in response.text


def test_the_page_loads_the_chat_from_the_frontend(shop, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://front.example")
    page = client.get("/widget", params={"site_key": SITE_KEYS[FERN]}).text
    assert 'src="https://front.example/widget-app.js"' in page
    assert 'href="https://front.example/widget-app.css"' in page
    assert 'data-shop-name="Fern &amp; Field"' in page
    assert f'data-site-key="{SITE_KEYS[FERN]}"' in page


@pytest.mark.parametrize("query", ["", "?site_key=nonsense", "?site_key=pk_" + "0" * 32])
def test_an_unknown_site_key_has_no_page(shop, query):  # noqa: F811
    assert client.get(f"/widget{query}").status_code == 404


def test_an_encoded_path_does_not_show_the_page(shop):  # noqa: F811
    """Netlify blocks /api/widget, but not every way to write it."""
    assert client.get(f"/%77idget?site_key={SITE_KEYS[KETTLE]}").status_code == 404


def test_the_script_is_served():
    response = client.get("/widget.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert "data-site-key" in response.text


# The settings of a shop


@pytest.fixture
def admins(shop):  # noqa: F811
    auth.recent_logins.clear()  # other tests sign in too
    save_account("kettle@example.com", PASSWORD, KETTLE)
    save_account("fern@example.com", PASSWORD, FERN)
    return log_in("kettle@example.com"), log_in("fern@example.com")


def test_a_shop_sets_only_its_own_domains(admins):
    kettle, fern = admins
    domains = ["https://fern.example", "http://127.0.0.1:8002", "https://fern.example"]
    response = fern.put("/shop/widget/domains", json={"allowed_domains": domains})
    assert response.status_code == 200
    expected = {"site_key": SITE_KEYS[FERN], "allowed_domains": domains[:2]}
    assert response.json() == expected
    assert fern.get("/shop/widget").json() == expected
    assert kettle.get("/shop/widget").json() == {
        "site_key": SITE_KEYS[KETTLE],
        "allowed_domains": ["https://signoff-demo.netlify.app"],
    }


@pytest.mark.parametrize(
    "domains",
    [
        ["https://a.example/path"],
        ["https://*.a.example"],
        ["http://a.example"],
        ["https://a.example; script-src *"],
        ["https://a.example\n"],
        ["*"],
        [f"https://a{n}.example" for n in range(21)],
    ],
)
def test_bad_domains_are_refused(admins, domains):
    fern = admins[1]
    response = fern.put("/shop/widget/domains", json={"allowed_domains": domains})
    assert response.status_code == 422
    assert fern.get("/shop/widget").json()["allowed_domains"] == []


def test_a_new_site_key_replaces_the_old_one(admins, monkeypatch):
    script(monkeypatch, "Hello.")
    kettle, fern = admins
    response = fern.post("/shop/keys/site/rotate")
    assert response.status_code == 200
    new = response.json()["key"]
    assert new != SITE_KEYS[FERN]
    assert fern.get("/shop/widget").json()["site_key"] == new
    assert post(headers(FERN)).status_code == 401
    assert post({"X-Site-Key": new}).status_code == 200
    assert kettle.get("/shop/widget").json()["site_key"] == SITE_KEYS[KETTLE]


def stored_secrets() -> dict:
    with admin_engine().connect() as connection:
        query = text("SELECT shop_id, customer_token_secret FROM widget_settings")
        return dict(connection.execute(query).all())


def test_the_secret_is_shown_once_and_stored_encrypted(admins, monkeypatch, caplog, sent):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("SHOP_SECRETS_KEY", key)
    kettle = admins[0]
    response = kettle.post("/shop/keys/customer_token/rotate")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    secret = response.json()["key"]

    stored = stored_secrets()
    assert stored[FERN] is None
    assert secret not in stored[KETTLE]
    assert Fernet(key).decrypt(stored[KETTLE]).decode() == secret
    assert secret not in kettle.get("/shop/widget").text

    signed = token(secret)
    script(monkeypatch, lookup(1001), "Done.")
    assert '"type":"done"' in post(headers(token=signed)).text
    assert post(headers(token=signed + "x")).status_code == 401
    monkeypatch.setenv("SHOP_SECRETS_KEY", Fernet.generate_key().decode())
    assert post(headers(token=signed)).status_code == 401  # logs the failed decryption

    logs, traces = caplog.text, everything(sent())
    assert "cannot be decrypted" in logs
    assert "lookup_order" in traces
    for hidden in (secret, signed, stored[KETTLE], ANA):
        assert hidden not in traces
    for hidden in (secret, signed, stored[KETTLE]):
        assert hidden not in logs


def test_without_the_key_there_is_no_new_secret(admins, monkeypatch):
    monkeypatch.delenv("SHOP_SECRETS_KEY", raising=False)
    response = admins[0].post("/shop/keys/customer_token/rotate")
    assert response.status_code == 409
    assert stored_secrets()[KETTLE] is None


def test_the_settings_need_a_shop_login(shop):  # noqa: F811
    assert browser().get("/shop/widget").status_code == 401
    assert browser().post("/shop/keys/site/rotate").status_code == 401


def test_the_page_knows_the_words_of_the_two_conflicts():
    """The widget restarts a chat only for these words (frontend/src/api.ts)."""
    page = (Path(__file__).parents[2] / "frontend/src/api.ts").read_text()
    assert f"'{chat.CUSTOMER_CHANGED}'" in page
    assert f"'{chat.REPLY_IN_PROGRESS}'" in page
