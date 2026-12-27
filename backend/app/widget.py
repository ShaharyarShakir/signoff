"""The chat widget (step 4 of version 2, see docs/v2/api.md).

A shop's site loads /widget.js, which adds an iframe with the page /widget. The page
loads the chat (frontend/src/widget.tsx) from the frontend. The settings of a shop are
on shop_router, which checks the staff login.
"""

from html import escape
from pathlib import Path
from secrets import token_hex
from string import Template
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import select, update

from app import customers
from app.config import frontend_origin
from app.db import shop_session
from app.models import WidgetSettings
from app.schemas import DomainsRequest, KeyOut, WidgetOut
from app.shops import shop_name, shop_of_site_key
from app.staff import StaffShop, shop_router

STATIC = Path(__file__).parent / "static"

router = APIRouter()


def settings_of(shop_id: str) -> WidgetOut:
    with shop_session(shop_id) as session:
        row = session.execute(
            select(WidgetSettings.site_key, WidgetSettings.allowed_domains).where(
                WidgetSettings.shop_id == shop_id
            )
        ).one()
    return WidgetOut(site_key=row.site_key, allowed_domains=row.allowed_domains)


@router.get("/widget.js")
def widget_script() -> FileResponse:
    return FileResponse(
        STATIC / "widget.js",
        media_type="text/javascript",
        headers={"Cache-Control": "max-age=300"},
    )


@router.get("/widget")
def widget_page(request: Request, site_key: str = "") -> HTMLResponse:
    """The page inside the iframe. A browser shows it only on the shop's domains."""
    # Netlify forwards /api/* to this server, and netlify.toml blocks /api/widget. This
    # also refuses an encoded spelling, such as /api/%77idget, that gets past it.
    if request.scope.get("raw_path", b"/widget") != b"/widget":
        raise HTTPException(404, "Not Found")
    shop_id = shop_of_site_key(site_key)
    if shop_id is None:
        raise HTTPException(404, "Unknown site key.")
    settings = settings_of(shop_id)
    # Checked when they were saved (app/schemas.py): exact origins and nothing else.
    domains = " ".join(settings.allowed_domains)
    page = Template((STATIC / "widget.html").read_text()).substitute(
        frontend=escape(frontend_origin()),
        shop_name=escape(shop_name(shop_id)),
        site_key=escape(settings.site_key),
        allowed_domains=escape(domains),
    )
    return HTMLResponse(
        page,
        headers={
            "Content-Security-Policy": f"frame-ancestors {domains or "'none'"}",
            "Cache-Control": "no-store",  # a change of the domains counts at once
        },
    )


@shop_router.get("/widget")
def widget_settings(shop_id: StaffShop) -> WidgetOut:
    return settings_of(shop_id)


@shop_router.put("/widget/domains")
def set_domains(request: DomainsRequest, shop_id: StaffShop) -> WidgetOut:
    with shop_session(shop_id) as session:
        session.execute(
            update(WidgetSettings)
            .where(WidgetSettings.shop_id == shop_id)
            .values(allowed_domains=list(dict.fromkeys(request.allowed_domains)))
        )
    return settings_of(shop_id)


# Step 5 adds the kind order_api.
@shop_router.post("/keys/{kind}/rotate")
def rotate_key(kind: Literal["site", "customer_token"], shop_id: StaffShop) -> KeyOut:
    if kind == "customer_token":
        secret = customers.new_secret(shop_id)
        if secret is None:
            raise HTTPException(409, "Customer sign-in is not set up on this server.")
        return KeyOut(key=secret)  # shown only this once
    site_key = f"pk_{token_hex(16)}"
    with shop_session(shop_id) as session:
        session.execute(
            update(WidgetSettings)
            .where(WidgetSettings.shop_id == shop_id)
            .values(site_key=site_key)
        )
    return KeyOut(key=site_key)
