import logging
import os

logger = logging.getLogger(__name__)


def _required_url(name: str) -> str:
    url = os.environ.get(name)
    if not url:
        raise RuntimeError(f"{name} is not set. See backend/.env.example.")
    return url


def database_url() -> str:
    """For the app: a role that sees only the rows of one shop at a time."""
    return _required_url("DATABASE_URL")


def admin_database_url() -> str:
    """For setup commands on the laptop: the owner of the tables. Never on Render."""
    return _required_url("ADMIN_DATABASE_URL")


def frontend_origin() -> str:
    """Where the page and the script of the widget are: the site on Netlify."""
    return os.environ.get("FRONTEND_ORIGIN", "http://localhost:5173").rstrip("/")


def backend_origin() -> str:
    """This server's own address. Render sets the variable by itself."""
    return os.environ.get("RENDER_EXTERNAL_URL", "http://localhost:8000").rstrip("/")


def cloudflare_setting(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        message = f"{name} is not set. See backend/.env.example."
        logger.error(message)  # chat.py logs only the type of an error
        raise RuntimeError(message)
    return value
