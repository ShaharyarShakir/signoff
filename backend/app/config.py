import logging
import os

logger = logging.getLogger(__name__)


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set. See backend/.env.example.")
    return url


def cloudflare_setting(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        message = f"{name} is not set. See backend/.env.example."
        logger.error(message)  # chat.py logs only the type of an error
        raise RuntimeError(message)
    return value
