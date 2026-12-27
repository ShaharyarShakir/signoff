"""Two demo shop sites with the chat widget: http://localhost:8001 and :8002.

Each is its own origin, like two real shops. Each server also plays the part of the
shop's own server: it signs a token for its one demo customer.

    cd backend && uv run --env-file .env --with cryptography --with pyjwt python ../demo/serve.py

This writes to the database of DATABASE_URL: it gives both demo shops a new secret and
allows these two sites. Never point it at the live database. The API must run with the
same SHOP_SECRETS_KEY.
"""

import json
import sys
import time
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from threading import Thread

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "backend"))

import jwt  # noqa: E402
from sqlalchemy import select, update  # noqa: E402

from app import customers  # noqa: E402
from app.db import shop_session  # noqa: E402
from app.models import WidgetSettings  # noqa: E402
from app.shops import FERN, KETTLE  # noqa: E402

BACKEND = "http://localhost:8000"
# folder, shop, port, the customer who can sign in
SITES = [
    ("kettle", KETTLE, 8001, "ana@example.com"),
    ("fern", FERN, 8002, "fay@example.com"),
]


def allow(shop_id: str, origin: str) -> str:
    """Add the site to the shop's allowed domains, and return the shop's site key."""
    with shop_session(shop_id) as session:
        query = select(WidgetSettings.site_key, WidgetSettings.allowed_domains)
        row = session.execute(query.where(WidgetSettings.shop_id == shop_id)).one()
        session.execute(
            update(WidgetSettings)
            .where(WidgetSettings.shop_id == shop_id)
            .values(allowed_domains=list(dict.fromkeys([*row.allowed_domains, origin])))
        )
    return row.site_key


class Site(BaseHTTPRequestHandler):
    def __init__(self, page: str, shop_id: str, secret: str, customer: str, *args) -> None:
        self.page, self.shop_id, self.secret, self.customer = page, shop_id, secret, customer
        super().__init__(*args)

    def do_GET(self) -> None:
        if self.path == "/":
            self.reply("text/html; charset=utf-8", self.page)
        elif self.path == "/token":
            # A real shop signs a token only for a customer who has logged in.
            now = int(time.time())
            claims = {"sub": self.customer, "shop": self.shop_id, "iat": now, "exp": now + 600}
            token = jwt.encode(claims, self.secret, algorithm="HS256")
            self.reply("application/json", json.dumps({"token": token}))
        else:
            self.send_error(404)

    def reply(self, content_type: str, body: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body.encode())


def main() -> None:
    servers = []
    for folder, shop_id, port, customer in SITES:
        secret = customers.new_secret(shop_id)
        if secret is None:
            sys.exit("Set SHOP_SECRETS_KEY to a Fernet key (docs/deploy.md).")
        site_key = allow(shop_id, f"http://localhost:{port}")
        page = Template((HERE / folder / "index.html").read_text()).substitute(
            backend=BACKEND, site_key=site_key, customer=customer
        )
        handler = partial(Site, page, shop_id, secret, customer)
        servers.append(ThreadingHTTPServer(("127.0.0.1", port), handler))
        print(f"{shop_id}: http://localhost:{port}")
    for server in servers:
        Thread(target=server.serve_forever, daemon=True).start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
