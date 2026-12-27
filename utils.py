"""Shared formatting, colored button helpers, UPI QR generator, and force-join check."""
import html
import io
import urllib.parse
from datetime import datetime
from typing import Any, Optional

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

try:
    import qrcode
except Exception:
    qrcode = None

SEP = "━━━━━━━━━━━━━━━━━━━━"


def esc(val: Any) -> str:
    return html.escape(str(val or ""))


def fmt_inr(amount: Any) -> str:
    try:
        n = round(float(amount or 0), 2)
    except Exception:
        n = 0.0
    if n == int(n):
        return f"₹{int(n):,}"
    return f"₹{n:,.2f}"


def fmt_dt(raw: Optional[str]) -> str:
    if not raw:
        return "—"
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y, %I:%M %p")
    except Exception:
        return str(raw)[:19]


def normalize_support(link: str) -> str:
    s = str(link or "").strip()
    if not s:
        return ""
    if s.startswith(("https://", "http://")):
        return s
    if s.startswith("@"):
        return f"https://t.me/{s[1:]}"
    if "t.me/" in s:
        return f"https://{s.lstrip('/')}"
    return f"https://t.me/{s}"


def B(
    text: str,
    data: Optional[str] = None,
    url: Optional[str] = None,
    style: Optional[str] = None,
) -> InlineKeyboardButton:
    """Create InlineKeyboardButton with Telegram Bot API colored style fallback."""
    kwargs: dict[str, Any] = {"text": text}
    if url:
        kwargs["url"] = url
    elif data is not None:
        kwargs["callback_data"] = data
    if style in ("primary", "success", "danger"):
        try:
            return InlineKeyboardButton(**kwargs, style=style)
        except TypeError:
            pass
    return InlineKeyboardButton(**kwargs)


def KB(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[r for r in rows if r])


def chunk(items: list[Any], size: int) -> list[list[Any]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


async def safe_edit(target: CallbackQuery | Message, text: str, kb: Optional[InlineKeyboardMarkup] = None) -> Any:
    if isinstance(target, CallbackQuery):
        msg = target.message
        if msg is None:
            return None
        try:
            if getattr(msg, "photo", None):
                try:
                    await msg.delete()
                except Exception:
                    pass
                return await msg.answer(text, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
            return await msg.edit_text(text, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
        except TelegramBadRequest as e:
            if "message is not modified" in str(e).lower():
                return msg
            try:
                return await msg.answer(text, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
            except Exception:
                return None
        except Exception:
            try:
                return await msg.answer(text, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
            except Exception:
                return None
    return await target.answer(text, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)


def build_upi_url(upi_id: str, payee_name: str, amount: float, note: str = "") -> str:
    params = {
        "pa": str(upi_id).strip(),
        "pn": str(payee_name or "TG_X_STOREZBOT").strip(),
        "am": f"{float(amount):.2f}",
        "cu": "INR",
    }
    if note:
        params["tn"] = str(note).strip()[:40]
    return "upi://pay?" + urllib.parse.urlencode(params)


def generate_qr_png(data: str) -> Optional[bytes]:
    if qrcode is None:
        return None
    qr = qrcode.QRCode(version=1, box_size=8, border=2)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def mask_secret(val: str) -> str:
    return "•••••• (hidden)" if val else "❌ not set"


async def check_force_join(bot: Any, user_id: int, channels: list[dict[str, Any]]) -> bool:
    if not channels:
        return True
    for ch in channels:
        cid = ch.get("chat_id")
        if not cid:
            continue
        try:
            member = await bot.get_chat_member(cid, user_id)
            status = getattr(member, "status", "")
            if status in ("left", "kicked", "banned"):
                return False
        except Exception:
            # If bot isn't admin in a force-join channel, don't lock out legitimate buyers
            continue
    return True


def vip_badge(tier: str) -> str:
    t = str(tier or "none").lower()
    if t == "diamond":
        return "💎 DIAMOND VIP"
    if t == "gold":
        return "🥇 GOLD VIP"
    if t == "silver":
        return "🥈 SILVER VIP"
    return "⚡️ MEMBER"


def vip_short(tier: str) -> str:
    t = str(tier or "none").lower()
    if t == "diamond":
        return "💎"
    if t == "gold":
        return "🥇"
    if t == "silver":
        return "🥈"
    return "⚡️"


def mask_name(name: str, uid: int = 0) -> str:
    s = str(name or "").strip()
    if not s:
        return f"User #{str(uid)[-4:]}" if uid else "Buyer"
    if len(s) <= 2:
        return s[0] + "•"
    return s[:2] + "•" * min(4, max(2, len(s) - 3)) + s[-1]


def E(key: str, fallback: str, custom_map: Optional[dict[str, Any]] = None) -> str:
    """Return Telegram premium <tg-emoji> when a custom emoji ID is configured, else clean Unicode emoji."""
    if isinstance(custom_map, dict):
        cid = str(custom_map.get(key) or "").strip()
        if cid.isdigit():
            return f'<tg-emoji emoji-id="{cid}">{fallback}</tg-emoji>'
    return fallback

