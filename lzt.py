"""Server 2 [Stable Acc] live marketplace API client (LZT / LSZ Market)."""
import ssl
import time
from typing import Any, Optional

import aiohttp
import certifi

import config
import db
from flags import _CODE_TO_NAME, country_name_for, flag_for

_session: Optional[aiohttp.ClientSession] = None
_bot_id: int = 0
_fx_cache: dict[str, float] = {"t": 0.0, "usd_inr": 88.0, "rub_inr": 0.95, "eur_inr": 92.0}
_bal_id_cache: dict[str, Any] = {"t": 0.0, "id": 0, "uid": 0}
_country_cache: dict[str, Any] = {"t": 0.0, "codes": []}

# Core popular countries always included even if live /params fails
FALLBACK_COUNTRIES: list[str] = sorted(
    [cc for cc in _CODE_TO_NAME.keys() if len(cc) == 2 and cc.isalpha()],
    key=lambda c: country_name_for(c),
)


def set_bot_id(bot_id: int) -> None:
    global _bot_id
    _bot_id = int(bot_id or 0)


def _bot_allowed() -> bool:
    if not config.ALLOWED_BOT_ID:
        return True
    return _bot_id == int(config.ALLOWED_BOT_ID)


async def _sess() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        ssl_ctx = ssl.create_default_context(cafile=certifi.where())
        connector = aiohttp.TCPConnector(ssl=ssl_ctx, limit=30)
        _session = aiohttp.ClientSession(connector=connector)
    return _session


async def close_session() -> None:
    global _session
    if _session and not _session.closed:
        await _session.close()
    _session = None


def is_configured() -> bool:
    _url, token, _rate = db.get_lsz_config()
    return bool(token) and _bot_allowed()


async def _fx_rates() -> dict[str, float]:
    now = time.time()
    if now - _fx_cache["t"] < 21600:
        return _fx_cache
    try:
        s = await _sess()
        async with s.get("https://open.er-api.com/v6/latest/USD", timeout=aiohttp.ClientTimeout(total=6)) as r:
            if r.status == 200:
                data = await r.json()
                rates = data.get("rates") or {}
                usd_inr = float(rates.get("INR") or 88.0)
                usd_rub = float(rates.get("RUB") or 92.0)
                usd_eur = float(rates.get("EUR") or 0.92)
                _fx_cache.update(
                    t=now,
                    usd_inr=usd_inr,
                    rub_inr=usd_inr / max(usd_rub, 1e-6),
                    eur_inr=usd_inr / max(usd_eur, 1e-6),
                )
    except Exception:
        pass
    return _fx_cache


def _err_msg(data: Any, default: str = "Server 2 request failed") -> str:
    if isinstance(data, dict):
        errs = data.get("errors")
        if isinstance(errs, list) and errs:
            return str(errs[0])
        if isinstance(errs, dict) and errs:
            return str(next(iter(errs.values())))
        if data.get("error"):
            return str(data["error"])
        if data.get("message"):
            return str(data["message"])
    return default


async def request(
    method: str,
    path: str,
    params: Optional[dict[str, Any]] = None,
    json_body: Optional[dict[str, Any]] = None,
    timeout: int = 12,
    token: Optional[str] = None,
    base_url: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    if not _bot_allowed():
        return 403, {"errors": ["Server 2 API key is locked to the authorized bot ID."]}
    cfg_url, cfg_tok, _ = db.get_lsz_config()
    url = (base_url or cfg_url or "https://prod-api.lzt.market").rstrip("/")
    tok = (token if token is not None else cfg_tok).strip()
    if not tok:
        return 0, {"errors": ["Server 2 is not configured (set LSZ_API_TOKEN)."]}
    headers = {"Authorization": f"Bearer {tok}", "Accept": "application/json"}
    try:
        s = await _sess()
        async with s.request(
            method,
            url + path,
            params=params,
            json=json_body,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as r:
            try:
                data = await r.json(content_type=None)
            except Exception:
                data = {"message": (await r.text())[:200]}
            return r.status, data if isinstance(data, dict) else {"data": data}
    except Exception as e:
        return 0, {"errors": [str(e)]}


async def get_balance(token: Optional[str] = None, base_url: Optional[str] = None) -> tuple[bool, float, str, str]:
    st, d = await request("GET", "/me", timeout=10, token=token, base_url=base_url)
    if st != 200 or d.get("errors"):
        return False, 0.0, "", _err_msg(d, f"HTTP {st}")
    user = d.get("user") or {}
    bal = float(user.get("balance") or 0.0)
    cur = str(user.get("currency") or "USD").upper()
    uid = int(user.get("user_id") or 0)
    if uid and token is None:
        _bal_id_cache["uid"] = uid
        db.set_setting("server2_user_id", uid)
    bals = user.get("balances") or []
    if bals and isinstance(bals[0], dict) and bals[0].get("balance_id"):
        bid = int(bals[0]["balance_id"])
        _bal_id_cache.update(t=time.time(), id=bid)
        if token is None:
            db.set_setting("server2_balance_id", bid)
    return True, bal, cur, ""


async def _get_my_user_id() -> int:
    if _bal_id_cache.get("uid"):
        return int(_bal_id_cache["uid"])
    saved = int(db.get_setting("server2_user_id", 0) or 0)
    if saved:
        _bal_id_cache["uid"] = saved
        return saved
    ok, _b, _c, _e = await get_balance()
    if ok and _bal_id_cache.get("uid"):
        return int(_bal_id_cache["uid"])
    return 0


async def _get_balance_id() -> int:
    now = time.time()
    if now - _bal_id_cache["t"] < 3600 and _bal_id_cache["id"]:
        return int(_bal_id_cache["id"])
    ok, _b, _c, _e = await get_balance()
    if ok and _bal_id_cache["id"]:
        return int(_bal_id_cache["id"])
    saved = int(db.get_setting("server2_balance_id", 0) or 0)
    return saved


async def get_all_country_codes(force: bool = False) -> list[str]:
    now = time.time()
    if not force and _country_cache["codes"] and now - _country_cache["t"] < 21600:
        return list(_country_cache["codes"])
    codes = list(FALLBACK_COUNTRIES)
    codes.sort(key=lambda cc: country_name_for(cc).lower())
    _country_cache.update(t=now, codes=codes)
    return list(codes)


def _to_inr(price: float, currency: str, custom_rate: float, fx: dict[str, float]) -> float:
    if custom_rate > 0:
        return price * custom_rate
    cur = (currency or "usd").lower()
    if cur == "inr":
        return price
    if cur == "rub":
        return price * fx["rub_inr"]
    if cur == "eur":
        return price * fx["eur_inr"]
    return price * fx["usd_inr"]


def _extract_country_code(item: dict[str, Any]) -> str:
    for k in ("telegram_country_code", "country_code", "item_origin_country"):
        v = str(item.get(k) or "").strip().upper()
        if len(v) == 2 and v.isalpha():
            return v
    return ""


def _calc_sell_price(inr_cost: float, pct: float, extra_inr: float, custom_price: Optional[float]) -> float:
    if custom_price is not None and custom_price > 0:
        # Never sell below base cost + markup protection
        return round(float(custom_price), 2)
    base = inr_cost * (1.0 + max(0.0, pct) / 100.0) + max(0.0, extra_inr)
    return round(max(1.0, base), 2)


def _is_premium_item(item: dict[str, Any], queried_premium: bool = False) -> bool:
    if "telegram_premium" in item or "telegram_premium_expires" in item:
        return bool(item.get("telegram_premium") or item.get("telegram_premium_expires"))
    return queried_premium


async def premium_listings(
    page: int = 1,
    cc: str = "",
    cat: str = "all",
    force_premium: bool = True,
) -> tuple[Optional[list[dict[str, Any]]], int, bool, Optional[str]]:
    """Fetch live Telegram accounts from connected panel; strictly Premium-only when force_premium=True."""
    _, _, custom_rate = db.get_lsz_config()
    pct = db.get_lsz_profit_pct()
    extra_inr = db.get_lsz_extra_inr()
    fx = await _fx_rates()
    cc_upper = str(cc or "").upper().strip()
    if cc_upper in ("", "ALL"):
        cc_upper = ""

    params: dict[str, Any] = {"order_by": "price_to_up", "page": max(1, int(page))}
    if cc_upper:
        params["country[]"] = cc_upper
    if force_premium or cat == "premium":
        params["premium"] = "yes"
    if cat == "nonspam":
        params["spam"] = "no"
    elif cat == "star":
        params["min_stars"] = 1
    elif cat == "old":
        params["session_age"] = 30
        params["session_age_period"] = "day"

    endpoint = "/telegram"
    if db.get_setting("panel_my_items_only", False):
        my_uid = await _get_my_user_id()
        if my_uid:
            endpoint = f"/user/{my_uid}/items"
            params["category_id"] = 24
            params["show"] = "active"

    st, d = await request("GET", endpoint, params=params, timeout=15)
    if st in (401, 403):
        return None, 0, False, _err_msg(d, "Authentication failed")
    if st == 0 or not isinstance(d, dict) or d.get("errors"):
        return None, 0, False, _err_msg(d)

    top_cur = str(d.get("currency") or "usd").lower()
    raw_items = d.get("items") or []
    total_items = int(d.get("totalItems") or len(raw_items))
    has_next = bool(d.get("hasNextPage"))

    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for it in raw_items:
        if not isinstance(it, dict):
            continue
        iid = int(it.get("item_id") or 0)
        if not iid or iid in seen:
            continue
        prem = _is_premium_item(it, queried_premium=bool(params.get("premium") == "yes"))
        if force_premium and not prem:
            continue
        raw_price = float(it.get("price") or 0.0)
        if raw_price <= 0:
            continue
        item_cc = _extract_country_code(it) or cc_upper or ""
        custom_price = db.get_country_price(item_cc) if item_cc else None
        cur = str(it.get("price_currency") or top_cur).lower()
        inr_cost = round(_to_inr(raw_price, cur, custom_rate, fx), 2)
        sell_price = _calc_sell_price(inr_cost, pct, extra_inr, custom_price)
        seen.add(iid)
        cname = country_name_for(item_cc) if item_cc else "Global"
        cflag = flag_for(item_cc) if item_cc else "🌍"
        title = str(it.get("title") or f"{cname} Premium TG").strip()[:50]
        spam = str(it.get("telegram_spam_block") or "")
        stars = int(it.get("telegram_stars_count") or 0)
        out.append(
            {
                "item_id": iid,
                "country_code": item_cc or "GL",
                "country_name": cname,
                "flag": cflag,
                "title": title,
                "lzt_price": raw_price,
                "inr_cost": inr_cost,
                "my_price": sell_price,
                "premium": prem,
                "stars": stars,
                "spam": spam,
            }
        )
    out.sort(key=lambda x: x["my_price"])
    return out, total_items, has_next, None


async def country_listings(cc: str, page: int = 1, cat: str = "all") -> tuple[Optional[list[dict[str, Any]]], int, bool, Optional[str]]:
    force_prem = bool(db.get_setting("panel_premium_only", True)) or cat == "premium"
    return await premium_listings(page=page, cc=cc, cat=cat, force_premium=force_prem)


def _extract_login_fields(item: dict[str, Any]) -> tuple[str, str, str]:
    ld = item.get("loginData") if isinstance(item.get("loginData"), dict) else {}
    phone = str(
        item.get("telegram_phone")
        or ld.get("phone")
        or ld.get("login")
        or item.get("phone")
        or ""
    ).strip()
    if phone and not phone.startswith("+") and phone.replace(" ", "").isdigit():
        phone = "+" + phone.replace(" ", "")
    pw = str(
        ld.get("password")
        or item.get("telegram_password_text")
        or item.get("telegram_password")
        or item.get("password")
        or ""
    ).strip()
    raw = str(ld.get("raw") or ld.get("session") or item.get("telegram_auth_key") or "").strip()
    return phone, pw, raw


async def buy_item(item_id: int, expected_lzt_price: float) -> tuple[bool, Optional[dict[str, Any]], str]:
    bal_id = await _get_balance_id()
    payload: dict[str, Any] = {"price": float(expected_lzt_price)}
    if bal_id:
        payload["balance_id"] = int(bal_id)
    st, d = await request("POST", f"/{int(item_id)}/fast-buy", json_body=payload, timeout=30)
    if st in (401, 403):
        return False, None, _err_msg(d, "Connected panel auth error")
    if st >= 400 or d.get("errors"):
        return False, None, _err_msg(d, "Purchase failed on connected panel")
    item = d.get("item") if isinstance(d.get("item"), dict) else {}
    phone, pw, raw = _extract_login_fields(item)
    if not phone or not pw:
        _, det = await request("GET", f"/{int(item_id)}", timeout=15)
        it2 = det.get("item") if isinstance(det.get("item"), dict) else {}
        if it2:
            p2, pw2, raw2 = _extract_login_fields(it2)
            phone = phone or p2
            pw = pw or pw2
            raw = raw or raw2
            if not item:
                item = it2
    cc = _extract_country_code(item) if item else ""
    return True, {
        "item_id": int(item_id),
        "phone": phone or f"ID-{item_id}",
        "password": pw,
        "raw": raw,
        "country_code": cc or "GL",
        "country": country_name_for(cc) if cc else "Global",
        "premium": _is_premium_item(item) if item else True,
    }, ""


async def get_login_bundle(item_id: int) -> tuple[str, str, str, str, str]:
    """Return (status, otp_code, 2fa_password, phone, human_message) for a purchased item."""
    st, d = await request("GET", f"/{int(item_id)}/telegram-login-code", timeout=20)
    phone = ""
    pw = ""

    async def _fill_item_details() -> None:
        nonlocal phone, pw
        _, det = await request("GET", f"/{int(item_id)}", timeout=12)
        it = det.get("item") if isinstance(det.get("item"), dict) else {}
        if it:
            p2, pw2, _ = _extract_login_fields(it)
            phone = phone or p2
            pw = pw or pw2

    if isinstance(d, dict):
        p_d, pw_d, _ = _extract_login_fields(d)
        phone = phone or p_d
        pw = pw or pw_d or str(d.get("password") or "").strip()

    if st == 404:
        await _fill_item_details()
        return "wait", "", pw, phone, "⏳ No login code received yet. Request OTP in Telegram first, then tap Refresh!"
    if st in (401, 403):
        return "fail", "", "", "", _err_msg(d, "Auth error")
    if isinstance(d, dict) and d.get("errors"):
        msg = _err_msg(d)
        if any(k in msg.lower() for k in ("not found", "no code", "wait")):
            await _fill_item_details()
            return "wait", "", pw, phone, "⏳ Waiting for OTP code on Telegram..."
        return "fail", "", pw, phone, msg

    code = ""
    codes = d.get("codes") if isinstance(d, dict) else None
    if isinstance(codes, list) and codes:
        first = codes[0]
        code = str(first.get("code") if isinstance(first, dict) else first).strip()
    if not code and isinstance(d, dict):
        code = str(d.get("code") or d.get("login_code") or "").strip()

    if not phone or not pw:
        await _fill_item_details()

    if not code:
        return "wait", "", pw, phone, "⏳ Waiting for OTP code on Telegram..."
    return "ok", code, pw, phone, "✅ Login code received!"


async def get_login_code(item_id: int) -> tuple[str, str, str, str]:
    status, code, pw, _phone, msg = await get_login_bundle(item_id)
    return status, code, pw, msg
