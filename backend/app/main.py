import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import documents, widget  # noqa: F401 (documents adds to shop_router)
from app.auth import router as auth_router
from app.chat import router as chat_router
from app.staff import platform_router, shop_router

app = FastAPI(title="signoff")

# Only the frontend may call this API from a browser. Staff pages do not need this rule:
# they use /api on their own address, which Netlify forwards (netlify.toml).
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.environ.get("FRONTEND_ORIGIN", "http://localhost:5173")],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(chat_router)
app.include_router(auth_router)
app.include_router(shop_router)
app.include_router(platform_router)
app.include_router(widget.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
