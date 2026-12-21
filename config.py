"""Environment configuration for TG_X_STOREZBOT (Account Store TG edition)."""
import os
from dotenv import load_dotenv

load_dotenv()


def _get_env(*names: str, default: str = "") -> str:
    for name in names:
        val = os.getenv(name, "").strip().strip("\"'")
        if val:
            return val
    return default


def _parse_int_list(raw: str) -> list[int]:
    out: list[int] = []
    for part in str(raw or "").replace(" ", "").split(","):
        if not part:
            continue
        try:
            n = int(part)
            if n not in out:
                out.append(n)
        except ValueError:
            continue
    return out


def _parse_str_list(raw: str) -> list[str]:
    return [p.strip() for p in str(raw or "").split(",") if p.strip()]


# Required Telegram Bot Token (from @BotFather)
BOT_TOKEN = _get_env("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("Missing required setting in environment: BOT_TOKEN")

# Owner / Admin Telegram IDs (first ID is treated as primary Owner)
ADMIN_IDS = _parse_int_list(_get_env("ADMIN_IDS", "ADMIN_ID", default="8841468118"))
if not ADMIN_IDS:
    raise RuntimeError("Missing required setting in environment: ADMIN_ID or ADMIN_IDS")
OWNER_ID = ADMIN_IDS[0]

# Optional lock so Server 2 LSZ/LZT API key only runs under this specific bot ID
ALLOWED_BOT_ID = int(_get_env("ALLOWED_BOT_ID", default="0") or 0)

# Branding (our own bot name & support)
BOT_TITLE = _get_env("BOT_TITLE", default="TG_X_STOREZBOT")
SUPPORT_LINK = _get_env("SUPPORT_LINK", default="https://t.me/RADHEBHAI_OP")

# Force-join & Logging defaults
LOG_CHANNELS = []
for _cid in (
    _get_env("LOG_CHANNEL_ID", default=""),
    _get_env("LOG_CHANNEL_ID_2", default="-1005814734952"),
):
    for _n in _parse_int_list(_cid):
        if _n not in LOG_CHANNELS:
            LOG_CHANNELS.append(_n)

CHECK_CHANNELS = _parse_int_list(_get_env("CHECK_CHANNELS", default="-1005814376664,-1005814734952"))
JOIN_URLS = _parse_str_list(_get_env("JOIN_URLS", default="https://t.me/RADHEBHAI_OP, https://t.me/RADHEBHAIP1"))

# Payment defaults (can also be updated live in /admin)
UPI_ID = _get_env("UPI_ID", default="sihagchoudhary1@fam")
UPI_NAME = _get_env("UPI_NAME", default=BOT_TITLE)

# Server 2 (LSZ / LZT Market) defaults — keep token in Railway Variables or /admin
LSZ_API_URL = _get_env("LSZ_API_URL", "LZT_API_URL", default="https://prod-api.lzt.market").rstrip("/")
LSZ_API_TOKEN = _get_env("LSZ_API_TOKEN", "LZT_API_TOKEN", default="")
LSZ_INR_RATE = float(_get_env("LSZ_INR_RATE", default="0") or 0)
LSZ_EXTRA_INR = float(_get_env("LSZ_EXTRA_INR", default="30") or 30)
LSZ_PROFIT_PCT = float(_get_env("LSZ_PROFIT_PCT", default="0") or 0)

# Persistent SQLite database (auto-uses Railway /data volume when mounted)
_default_db = "/data/account_store.db" if os.path.isdir("/data") else "account_store.db"
SQLITE_PATH = _get_env("SQLITE_PATH", default=_default_db)

# Railway healthcheck port
_default_port = "8080" if os.getenv("RAILWAY_ENVIRONMENT") else "0"
PORT = int(_get_env("PORT", default=_default_port) or 0)
