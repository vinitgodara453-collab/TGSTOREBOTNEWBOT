"""Server 2 [Stable Acc] live marketplace API client (LZT / LSZ Market)."""
from datetime import datetime, timezone
import math
import ssl
import time
from typing import Any, Optional

import aiohttp
import certifi

import config
import db
from flags import _A2, _CODE_TO_NAME, _norm, country_name_for, flag_for

_session: Optional[aiohttp.ClientSession] = None
_bot_id: int = 0
_fx_cache: dict[str, float] = {"t": 0.0, "usd_inr": 88.0, "rub_inr": 0.95, "eur_inr": 92.0}
_bal_id_cache: dict[str, Any] = {"t": 0.0, "id": 0, "uid": 0}
_country_cache: dict[str, Any] = {"t": 0.0, "codes": []}
_POOL_CACHE: dict[tuple[str, str, bool, bool], tuple[float, list[dict[str, Any]], int]] = {}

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


_DIAL_TO_CC: list[tuple[str, str]] = sorted(
    [
        ("880", "BD"), ("977", "NP"), ("971", "AE"), ("966", "SA"), ("964", "IQ"),
        ("962", "JO"), ("965", "KW"), ("968", "OM"), ("974", "QA"), ("973", "BH"),
        ("855", "KH"), ("852", "HK"), ("886", "TW"), ("380", "UA"), ("234", "NG"),
        ("254", "KE"), ("212", "MA"), ("213", "DZ"), ("216", "TN"), ("998", "UZ"),
        ("994", "AZ"), ("992", "TJ"), ("996", "KG"), ("375", "BY"), ("374", "AM"),
        ("995", "GE"), ("91", "IN"), ("92", "PK"), ("94", "LK"), ("95", "MM"),
        ("98", "IR"), ("90", "TR"), ("62", "ID"), ("60", "MY"), ("63", "PH"),
        ("65", "SG"), ("66", "TH"), ("84", "VN"), ("86", "CN"), ("81", "JP"),
        ("82", "KR"), ("61", "AU"), ("44", "GB"), ("49", "DE"), ("33", "FR"),
        ("34", "ES"), ("39", "IT"), ("31", "NL"), ("48", "PL"), ("40", "RO"),
        ("55", "BR"), ("54", "AR"), ("52", "MX"), ("57", "CO"), ("56", "CL"),
        ("51", "PE"), ("27", "ZA"), ("20", "EG"), ("7", "RU"), ("1", "US"),
    ],
    key=lambda x: -len(x[0]),
)


def _extract_country_code(item: dict[str, Any]) -> str:
    for k in ("telegram_country_code", "country_code", "item_origin_country", "telegram_country", "country"):
        raw = str(item.get(k) or "").strip()
        if not raw:
            continue
        up = raw.upper()
        if len(up) == 2 and up.isalpha() and up in _CODE_TO_NAME:
            return up
        if len(up) == 2 and up.isalpha():
            return up
        a2 = _A2.get(_norm(raw))
        if a2:
            return a2
    # Fallback: infer from phone calling prefix if present
    ld = item.get("loginData") if isinstance(item.get("loginData"), dict) else {}
    phone = str(item.get("telegram_phone") or ld.get("phone") or ld.get("login") or item.get("phone") or "")
    digits = "".join(ch for ch in phone if ch.isdigit())
    if digits:
        for prefix, cc in _DIAL_TO_CC:
            if digits.startswith(prefix):
                return cc
    return ""


def _parse_expiry_ts(val: Any) -> Optional[float]:
    if val is None or val == "" or val is False:
        return None
    if isinstance(val, (int, float)):
        ts = float(val)
        if ts <= 0:
            return None
        # Convert millisecond timestamps to seconds
        if ts > 1e12:
            ts /= 1000.0
        # Only treat plausible epoch timestamps (> year 2020)
        return ts if ts > 1577836800 else None
    s = str(val).strip()
    if not s:
        return None
    try:
        num = float(s)
        if num > 1e12:
            num /= 1000.0
        return num if num > 1577836800 else None
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def _extract_premium_info(item: dict[str, Any], is_prem: bool) -> dict[str, Any]:
    """Return {'days', 'until', 'short', 'label'} describing remaining Telegram Premium duration."""
    if not is_prem:
        return {"days": 0, "until": "", "short": "", "label": "No Premium"}

    now = time.time()
    exp_ts: Optional[float] = None
    for k in (
        "telegram_premium_expires",
        "premium_expires",
        "telegram_premium_expiration_date",
        "telegram_premium_expiry",
        "premium_expiration",
        "telegram_premium_until",
    ):
        exp_ts = _parse_expiry_ts(item.get(k))
        if exp_ts:
            break

    if exp_ts:
        diff = exp_ts - now
        until_str = datetime.fromtimestamp(exp_ts, tz=timezone.utc).strftime("%d %b %Y")
        if diff <= 0:
            return {"days": 0, "until": until_str, "short": "Exp", "label": f"Expired ({until_str})"}
        days = max(1, int(math.ceil(diff / 86400.0)))
        if days >= 365:
            short = f"{round(days / 365, 1):g}y"
            label = f"{days} days left (~{round(days / 30)} mo · till {until_str})"
        elif days >= 30:
            short = f"{days}d"
            label = f"{days} days left (~{round(days / 30, 1):g} mo · till {until_str})"
        else:
            short = f"{days}d"
            label = f"{days} day{'s' if days != 1 else ''} left (till {until_str})"
        return {"days": days, "until": until_str, "short": short, "label": label}

    # Secondary fallback: explicit duration / months / days field
    for k in ("telegram_premium_days", "premium_days"):
        v = item.get(k)
        if v is not None and str(v).strip().isdigit() and int(v) > 0:
            d = int(v)
            return {"days": d, "until": "", "short": f"{d}d", "label": f"{d} days left"}
    for k in ("telegram_premium_months", "premium_months"):
        v = item.get(k)
        if v is not None and str(v).strip().isdigit() and int(v) > 0:
            m = int(v)
            d = m * 30
            return {"days": d, "until": "", "short": f"{d}d", "label": f"~{m} month{'s' if m != 1 else ''} ({d} days)"}

    return {"days": None, "until": "", "short": "Prem", "label": "Active 👑 (expiry not listed)"}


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


def premium_filter_config() -> tuple[int, int, float]:
    """Return (min_days_exclusive, short_max_days, short_max_price_inr)."""
    try:
        min_days = max(0, int(db.get_setting("panel_min_premium_days", 15)))
    except Exception:
        min_days = 15
    try:
        short_max_days = max(0, int(db.get_setting("panel_short_max_days", 2)))
    except Exception:
        short_max_days = 2
    try:
        short_max_price = max(0.0, float(db.get_setting("panel_short_max_price_inr", 20.0)))
    except Exception:
        short_max_price = 20.0
    return min_days, short_max_days, short_max_price


def passes_premium_filter(days: Optional[int], price_inr: float) -> bool:
    """Keep only Premium accounts with >15 days left, OR 1–2 days left priced <= ₹20."""
    min_days, short_max_days, short_max_price = premium_filter_config()
    if days is None or days <= 0:
        return False
    if days > min_days:
        return True
    if 1 <= days <= short_max_days and float(price_inr) <= short_max_price:
        return True
    return False


async def _fetch_listings_page(
    page: int = 1,
    cc: str = "",
    cat: str = "all",
    force_premium: bool = True,
) -> tuple[Optional[list[dict[str, Any]]], int, int, bool, Optional[str]]:
    """Fetch one page from connected panel and return (filtered_items, raw_count, total_items, has_next, err)."""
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
        return None, 0, 0, False, _err_msg(d, "Authentication failed")
    if st == 0 or not isinstance(d, dict) or d.get("errors"):
        return None, 0, 0, False, _err_msg(d)

    top_cur = str(d.get("currency") or "usd").lower()
    raw_items = d.get("items") or []
    raw_count = len(raw_items)
    total_items = int(d.get("totalItems") or raw_count)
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
        pinfo = _extract_premium_info(it, prem)
        if force_premium and not passes_premium_filter(pinfo["days"], sell_price):
            continue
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
                "premium_days": pinfo["days"],
                "premium_until": pinfo["until"],
                "premium_short": pinfo["short"],
                "premium_label": pinfo["label"],
                "stars": stars,
                "spam": spam,
            }
        )
    out.sort(key=lambda x: x["my_price"])
    return out, raw_count, total_items, has_next, None


async def premium_listings(
    page: int = 1,
    cc: str = "",
    cat: str = "all",
    force_premium: bool = True,
) -> tuple[Optional[list[dict[str, Any]]], int, bool, Optional[str]]:
    """Fetch live Telegram accounts from connected panel; applies strict >15d / 1-2d<=₹20 rule when force_premium=True."""
    out, _raw_count, total_items, has_next, err = await _fetch_listings_page(
        page=page,
        cc=cc,
        cat=cat,
        force_premium=force_premium,
    )
    if err or out is None:
        return None, 0, False, err
    return out, total_items, has_next, None


async def country_listings(cc: str, page: int = 1, cat: str = "all") -> tuple[Optional[list[dict[str, Any]]], int, bool, Optional[str]]:
    force_prem = bool(db.get_setting("panel_premium_only", True)) or cat == "premium"
    return await premium_listings(page=page, cc=cc, cat=cat, force_premium=force_prem)


async def fetch_premium_pool(
    cc: str = "",
    cat: str = "all",
    force_premium: bool = True,
    max_pages: int = 8,
    force_refresh: bool = False,
) -> tuple[Optional[list[dict[str, Any]]], int, Optional[str]]:
    """Fetch multiple pages of filtered live Premium accounts (cached 60s) for exact duration bucketing."""
    cc_key = str(cc or "").upper().strip()
    if cc_key == "ALL":
        cc_key = ""
    my_only = bool(db.get_setting("panel_my_items_only", False))
    min_days, short_max_days, short_max_price = premium_filter_config()
    cache_key = (cc_key, str(cat or "all"), bool(force_premium), my_only, min_days, short_max_days, short_max_price)
    now = time.time()
    if not force_refresh:
        cached = _POOL_CACHE.get(cache_key)
        if cached and now - cached[0] < 60.0:
            return list(cached[1]), cached[2], None

    merged: dict[int, dict[str, Any]] = {}
    for pg in range(1, max(1, int(max_pages)) + 1):
        items, raw_count, _total, has_next, err = await _fetch_listings_page(
            page=pg,
            cc=cc_key,
            cat=cat,
            force_premium=force_premium,
        )
        if err:
            if pg == 1:
                return None, 0, err
            break
        if raw_count == 0:
            break
        for it in (items or []):
            merged[int(it["item_id"])] = it
        if not has_next:
            break

    out = list(merged.values())
    out.sort(key=lambda x: x["my_price"])
    _POOL_CACHE[cache_key] = (now, out, len(out))
    return out, len(out), None


def _duration_label(days: Optional[int]) -> tuple[str, str]:
    if days is None or days <= 0:
        return "Active (No Date)", "Prem"
    if days == 1:
        return "1 Day", "1d"
    if days < 30:
        return f"{days} Days", f"{days}d"
    if days >= 365:
        yrs = round(days / 365.0, 1)
        return f"{days} Days ({yrs:g} yr)", f"{yrs:g}y"
    mos = round(days / 30.0, 1)
    if mos == int(mos):
        return f"{days} Days ({int(mos)} mo)", f"{days}d"
    return f"{days} Days (~{mos:g} mo)", f"{days}d"


def group_by_duration(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group live Premium accounts into separate buckets by exact remaining days."""
    buckets: dict[str, dict[str, Any]] = {}
    for it in items:
        raw_days = it.get("premium_days")
        if isinstance(raw_days, int) and raw_days > 0:
            key = str(raw_days)
            sort_days = raw_days
            lbl, short = _duration_label(raw_days)
        else:
            key = "unknown"
            sort_days = 10**9
            lbl, short = _duration_label(None)
        b = buckets.get(key)
        if b is None:
            b = {
                "key": key,
                "label": lbl,
                "short": short,
                "days": raw_days if isinstance(raw_days, int) and raw_days > 0 else None,
                "sort_days": sort_days,
                "count": 0,
                "min_price": float(it["my_price"]),
                "items": [],
            }
            buckets[key] = b
        b["items"].append(it)
        b["count"] += 1
        if float(it["my_price"]) < b["min_price"]:
            b["min_price"] = float(it["my_price"])

    out = list(buckets.values())
    for b in out:
        b["items"].sort(key=lambda x: x["my_price"])
    out.sort(key=lambda b: b["sort_days"])
    return out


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
    is_prem = _is_premium_item(item, queried_premium=True) if item else True
    pinfo = _extract_premium_info(item, is_prem) if item else {"days": None, "until": "", "short": "Prem", "label": "Active 👑"}
    return True, {
        "item_id": int(item_id),
        "phone": phone or f"ID-{item_id}",
        "password": pw,
        "raw": raw,
        "country_code": cc or "GL",
        "country": country_name_for(cc) if cc else "Global",
        "premium": is_prem,
        "premium_days": pinfo["days"],
        "premium_until": pinfo["until"],
        "premium_label": pinfo["label"],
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
