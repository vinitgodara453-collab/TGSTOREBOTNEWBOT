"""Choose a Server (exact Screenshot 2 layout) + Server 1, Server 2 (LZT live), and Server 3 purchase flows."""
import math
import time
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

import db
import lzt
from flags import country_name_for, flag_for
from i18n import tr
from utils import B, KB, SEP, chunk, esc, fmt_inr, safe_edit, vip_badge

router = Router()

# Short-lived listing cache so fast-buy verifies expected price cleanly
_S2_LIST_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _lang(uid: int) -> str:
    return db.get_user_lang(uid)


async def _notify_logs(bot, text: str) -> None:
    for cid in (db.get_setting("log_channels", []) or []):
        try:
            await bot.send_message(int(cid), text, parse_mode="HTML", disable_web_page_preview=True)
        except Exception:
            continue


# ==================== Choose a Server (Screenshot 2) ====================

@router.message(Command("buy"))
async def cmd_buy(msg: Message) -> None:
    if db.get_setting("panel_premium_only", True):
        return await msg.answer(
            f"👑 <b>PREMIUM STORE</b>\n{SEP}\n<i>Tap below to browse live accounts grouped by exact Premium validity:</i>",
            parse_mode="HTML",
            reply_markup=KB([B("👑 Browse Premium Stock", "s2:dur:ALL:all:0", style="success")]),
        )
    await msg.answer(
        f"🛒 <b>BUY ACCOUNTS</b>\n{SEP}\n<i>Select a server below:</i>",
        parse_mode="HTML",
        reply_markup=KB([B("🖥 Choose Server", "store:servers", style="primary")]),
    )


@router.callback_query(F.data == "store:servers")
async def cb_servers(cq: CallbackQuery) -> None:
    try:
        await cq.answer()
    except Exception:
        pass
    if db.get_setting("panel_premium_only", True):
        return await _render_s2_durations(cq, cc="ALL", cat="all", page=0)

    lang = _lang(cq.from_user.id)
    text = (
        f"{tr(lang, 'choose_server_title')}\n\n"
        f"{tr(lang, 's1_desc')}\n\n"
        f"{tr(lang, 's2_desc')}\n\n"
        f"{tr(lang, 's3_desc')}\n\n"
        f"{tr(lang, 'pick_server')}"
    )
    rows = []
    if db.get_setting("server1_enabled", True):
        rows.append([B(tr(lang, "btn_s1"), "stk:cty:s1:0", style="success")])
    if db.get_setting("server2_enabled", True):
        rows.append([B(tr(lang, "btn_s2"), "s2:lst:ALL:1:all", style="primary")])
    if db.get_setting("server3_enabled", True):
        rows.append([B(tr(lang, "btn_s3"), "stk:cty:s3:0", style="danger")])
    rows.append([B(tr(lang, "btn_back"), "home:main")])
    await safe_edit(cq, text, KB(*rows))


# ==================== Server 1 [Main Server] & Server 3 [Budget Acc] ====================

@router.callback_query(F.data.startswith("stk:cty:"))
async def cb_stk_countries(cq: CallbackQuery) -> None:
    _, _, srv, page_s = cq.data.split(":")
    page = max(0, int(page_s))
    try:
        await cq.answer()
    except Exception:
        pass
    lang = _lang(cq.from_user.id)
    label = "Server 1 [Main Server]" if srv == "s1" else "Server 3 [Budget Acc]"
    ctys = db.list_stock_countries(srv)
    if not ctys:
        return await safe_edit(
            cq,
            f"🖥 <b>{label}</b>\n{SEP}\n<i>No accounts in stock right now. Check back soon or try another server!</i>",
            KB([B("🖥 Switch Server", "store:servers", style="primary")], [B(tr(lang, "btn_back"), "home:main")]),
        )
    per = 12
    pages = max(1, math.ceil(len(ctys) / per))
    page = min(page, pages - 1)
    slice_ctys = ctys[page * per : (page + 1) * per]
    btns = [
        B(f"{flag_for(c['country_code'])} {c['country_name'][:12]} ({c['cnt']}) · {fmt_inr(c['min_price'])}", f"stk:lst:{srv}:{c['country_code']}:0", style="primary")
        for c in slice_ctys
    ]
    rows = chunk(btns, 2)
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", f"stk:cty:{srv}:{page - 1}"))
    if page + 1 < pages:
        nav.append(B("Next ➡️", f"stk:cty:{srv}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([B(tr(lang, "btn_back"), "store:servers")])
    await safe_edit(
        cq,
        f"🖥 <b>{label}</b>\n{SEP}\n<i>Select a country (Page {page + 1}/{pages}):</i>",
        KB(*rows),
    )


@router.callback_query(F.data.startswith("stk:lst:"))
async def cb_stk_list(cq: CallbackQuery) -> None:
    _, _, srv, cc, page_s = cq.data.split(":")
    page = max(0, int(page_s))
    try:
        await cq.answer()
    except Exception:
        pass
    items, total = db.list_available_stock(srv, country_code=cc, page=page, per_page=6)
    label = "Server 1 [Main Server]" if srv == "s1" else "Server 3 [Budget Acc]"
    cname = country_name_for(cc)
    if not items:
        return await safe_edit(
            cq,
            f"{flag_for(cc)} <b>{esc(cname)}</b> — {label}\n{SEP}\n<i>Sold out right now!</i>",
            KB([B("⬅️ Countries", f"stk:cty:{srv}:0")]),
        )
    rows = [
        [B(f"{flag_for(cc)} {it['title'][:20]} · {fmt_inr(it['price'])}", f"stk:view:{it['id']}", style="success")]
        for it in items
    ]
    pages = max(1, math.ceil(total / 6))
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", f"stk:lst:{srv}:{cc}:{page - 1}"))
    if page + 1 < pages:
        nav.append(B("Next ➡️", f"stk:lst:{srv}:{cc}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([B("⬅️ Countries", f"stk:cty:{srv}:0")])
    await safe_edit(
        cq,
        f"{flag_for(cc)} <b>{esc(cname)}</b> · {label}\n{SEP}\n<i>{total} account(s) available (Page {page + 1}/{pages}):</i>",
        KB(*rows),
    )


@router.callback_query(F.data.startswith("stk:view:"))
async def cb_stk_view(cq: CallbackQuery) -> None:
    sid = int(cq.data.split(":", 2)[2])
    it = db.get_stock_item(sid)
    if not it or it["status"] != "available":
        return await cq.answer("This account was just sold out.", show_alert=True)
    await cq.answer()
    bal = db.get_balance(cq.from_user.id)
    srv_name = "Server 1 [Main Server]" if it["server"] == "s1" else "Server 3 [Budget Acc]"
    note_line = f"\n• <b>Note:</b> {esc(it['notes'])}" if it.get("notes") else ""
    text = (
        f"📱 <b>{esc(it['title'])}</b>\n{SEP}\n"
        f"• <b>Server:</b> {srv_name}\n"
        f"• <b>Country:</b> {flag_for(it['country_code'])} {esc(it['country_name'])}\n"
        f"• <b>Price:</b> <b>{fmt_inr(it['price'])}</b>\n"
        f"• <b>Your Balance:</b> {fmt_inr(bal)}{note_line}\n\n"
        "<i>Instant automated delivery right after confirmation.</i>"
    )
    kb = KB(
        [B(f"✅ Buy Now — {fmt_inr(it['price'])}", f"stk:buy:{sid}", style="success")],
        [B("💳 Deposit Funds", "dep:start", style="primary")],
        [B("⬅️ Back", f"stk:lst:{it['server']}:{it['country_code']}:0")],
    )
    await safe_edit(cq, text, kb)


@router.callback_query(F.data.startswith("stk:buy:"))
async def cb_stk_buy(cq: CallbackQuery) -> None:
    sid = int(cq.data.split(":", 2)[2])
    order, status = db.buy_stock_atomic(cq.from_user.id, sid)
    if status == "sold_out":
        return await cq.answer("❌ Sorry, this account is already sold out!", show_alert=True)
    if status == "low_balance":
        return await cq.answer(tr(_lang(cq.from_user.id), "low_bal"), show_alert=True)
    await cq.answer("✅ Purchase successful!")
    new_bal = db.get_balance(cq.from_user.id)
    text = (
        f"🎉 <b>ORDER DELIVERED #{order['id']}</b>\n{SEP}\n"
        f"• <b>Country:</b> {flag_for(order['country_code'])} {esc(order['country_name'])}\n"
        f"• <b>Paid:</b> <b>{fmt_inr(order['price'])}</b>\n"
        f"• <b>Remaining Balance:</b> {fmt_inr(new_bal)}\n\n"
        f"<b>Account Credentials:</b>\n<pre>{esc(order['credentials'])}</pre>\n"
        "<i>Please change/secure your session promptly.</i>"
    )
    kb = KB(
        [B("🛍 My Orders", "home:orders:0", style="primary"), B("🏠 Main Menu", "home:main")],
    )
    await safe_edit(cq, text, kb)
    await _notify_logs(
        cq.bot,
        f"🛒 <b>New Order #{order['id']} ({order['server'].upper()})</b>\n"
        f"• Buyer: <code>{cq.from_user.id}</code> ({esc(cq.from_user.full_name)})\n"
        f"• Country: {flag_for(order['country_code'])} {esc(order['country_name'])}\n"
        f"• Amount: <b>{fmt_inr(order['price'])}</b>",
    )


# ==================== Connected Panel — Live Telegram Premium Accounts ====================

@router.callback_query(F.data.startswith("s2:cty:"))
async def cb_s2_countries(cq: CallbackQuery) -> None:
    page = max(0, int(cq.data.split(":", 2)[2]))
    try:
        await cq.answer()
    except Exception:
        pass
    if not lzt.is_configured():
        back_cb = "home:main" if db.get_setting("panel_premium_only", True) else "store:servers"
        return await safe_edit(
            cq,
            f"👑 <b>Connected Panel — Premium Store</b>\n{SEP}\n"
            "<i>Connected Panel API is not configured yet. Admin can set <code>LSZ_API_TOKEN</code> in Railway Variables or /admin → 🌐 Connected Panel.</i>",
            KB([B("↩️ Back", back_cb)]),
        )
    codes = await lzt.get_all_country_codes()
    per = 16
    pages = max(1, math.ceil(len(codes) / per))
    page = min(page, pages - 1)
    slice_codes = codes[page * per : (page + 1) * per]
    c_prices = db.get_all_country_prices()

    btns = []
    for cc in slice_codes:
        cp = c_prices.get(cc)
        tag = f" {fmt_inr(cp)}" if cp else ""
        btns.append(B(f"{flag_for(cc)} {country_name_for(cc)[:12]}{tag}", f"s2:dur:{cc}:all:0", style="primary"))
    rows = [[B("👑 All Premium (By Days)", "s2:dur:ALL:all:0", style="success")]]
    rows.extend(chunk(btns, 2))
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", f"s2:cty:{page - 1}"))
    nav.append(B(f"📄 {page + 1}/{pages}", "noop"))
    if page + 1 < pages:
        nav.append(B("Next ➡️", f"s2:cty:{page + 1}"))
    rows.append(nav)
    back_cb = "s2:dur:ALL:all:0" if db.get_setting("panel_premium_only", True) else "store:servers"
    rows.append([B("↩️ Back", back_cb)])
    await safe_edit(
        cq,
        f"🌍 <b>Browse Premium By Country</b> ({len(codes)})\n{SEP}\n<i>Pick a country to see <b>👑 Telegram Premium</b> accounts grouped by remaining days:</i>",
        KB(*rows),
    )


async def _render_s2_durations(
    cq: CallbackQuery,
    cc: str = "ALL",
    cat: str = "all",
    page: int = 0,
    refresh: bool = False,
) -> None:
    if not lzt.is_configured():
        back_cb = "home:main" if db.get_setting("panel_premium_only", True) else "store:servers"
        return await safe_edit(
            cq,
            f"👑 <b>Connected Panel — Premium Store</b>\n{SEP}\n"
            "<i>Connected Panel API is not configured yet. Admin can set <code>LSZ_API_TOKEN</code> in Railway Variables or /admin → 🌐 Connected Panel.</i>",
            KB([B("↩️ Back", back_cb)]),
        )

    prem_only = bool(db.get_setting("panel_premium_only", True))
    is_all = cc.upper() == "ALL"
    items, total, err = await lzt.fetch_premium_pool(
        cc="" if is_all else cc,
        cat=cat,
        force_premium=prem_only or cat == "premium",
        max_pages=8,
        force_refresh=refresh,
    )
    cname = "All Countries" if is_all else country_name_for(cc)
    cflag = "👑" if is_all else flag_for(cc)

    if err:
        return await safe_edit(
            cq,
            f"{cflag} <b>{esc(cname)}</b> — Connected Panel\n{SEP}\n❌ <code>{esc(err)}</code>",
            KB(
                [B("🔄 Retry", f"s2:dur:{cc}:{cat}:0:r", style="success"), B("🌍 By Country", "s2:cty:0", style="primary")],
                [B("🏠 Main Menu", "home:main")],
            ),
        )
    if not items:
        rows_empty = [[B("🔄 Refresh", f"s2:dur:{cc}:all:0:r", style="primary"), B("🌍 By Country", "s2:cty:0", style="primary")]]
        if not is_all:
            rows_empty.append([B("👑 All Countries Premium", "s2:dur:ALL:all:0", style="success")])
        rows_empty.append([B("↩️ Main Menu", "home:main")])
        return await safe_edit(
            cq,
            f"{cflag} <b>{esc(cname)} — 👑 Premium By Days</b>\n{SEP}\n<i>No live Telegram Premium accounts matched right now. Tap Refresh or pick another country.</i>",
            KB(*rows_empty),
        )

    buckets = lzt.group_by_duration(items)
    per = 14
    pages = max(1, math.ceil(len(buckets) / per))
    page = max(0, min(page, pages - 1))
    slice_b = buckets[page * per : (page + 1) * per]

    rows = [
        [
            B("👑 All" + (" ✓" if cat in ("all", "premium") else ""), f"s2:dur:{cc}:all:0", style="primary"),
            B("🛡 No-Spam" + (" ✓" if cat == "nonspam" else ""), f"s2:dur:{cc}:nonspam:0", style="primary"),
            B("⭐ +Stars" + (" ✓" if cat == "star" else ""), f"s2:dur:{cc}:star:0", style="primary"),
        ],
        [
            B("🌍 By Country", "s2:cty:0", style="primary"),
            B("🔄 Refresh Stock", f"s2:dur:{cc}:{cat}:{page}:r", style="success"),
        ],
    ]
    dur_btns = [
        B(f"👑 {b['label']} ({b['count']}) · {fmt_inr(b['min_price'])}", f"s2:dl:{cc}:{cat}:{b['key']}:0", style="success")
        for b in slice_b
    ]
    rows.extend(chunk(dur_btns, 2))

    if pages > 1:
        nav = []
        if page > 0:
            nav.append(B("⬅️ Prev", f"s2:dur:{cc}:{cat}:{page - 1}"))
        nav.append(B(f"📄 {page + 1}/{pages}", "noop"))
        if page + 1 < pages:
            nav.append(B("Next ➡️", f"s2:dur:{cc}:{cat}:{page + 1}"))
        rows.append(nav)

    rows.append([B(f"📋 View All Mixed ({len(items)})", f"s2:lst:{cc}:1:{cat}", style="primary")])
    if not is_all:
        rows.append([B("👑 All Countries", "s2:dur:ALL:all:0"), B("🏠 Main Menu", "home:main")])
    else:
        rows.append([B("↩️ Main Menu", "home:main")])

    min_d, short_d, short_p = lzt.premium_filter_config()
    rule_txt = f"&gt;{min_d} days left, or 1–{short_d} days ≤ ₹{short_p:g}"
    scope_note = (
        f"Showing <b>{len(items)}</b> live accounts grouped into <b>{len(buckets)}</b> duration button(s).\n"
        f"🔒 <b>Filter:</b> <i>{rule_txt}</i>"
    )
    await safe_edit(
        cq,
        f"{cflag} <b>{esc(cname)} — 👑 Premium By Validity</b>\n{SEP}\n"
        f"{scope_note}\n\n"
        "<i>Pick a duration button below — every account inside has that exact remaining Premium validity:</i>",
        KB(*rows),
    )


async def _render_s2_duration_items(
    cq: CallbackQuery,
    cc: str,
    cat: str,
    dur_key: str,
    page: int = 0,
) -> None:
    if not lzt.is_configured():
        return await safe_edit(
            cq,
            f"👑 <b>Connected Panel — Premium Store</b>\n{SEP}\n<i>Connected Panel API is not configured yet.</i>",
            KB([B("↩️ Main Menu", "home:main")]),
        )

    prem_only = bool(db.get_setting("panel_premium_only", True))
    is_all = cc.upper() == "ALL"
    items, _total, err = await lzt.fetch_premium_pool(
        cc="" if is_all else cc,
        cat=cat,
        force_premium=prem_only or cat == "premium",
        max_pages=8,
        force_refresh=False,
    )
    if err:
        return await safe_edit(
            cq,
            f"❌ <code>{esc(err)}</code>",
            KB([B("⬅️ Back to Days", f"s2:dur:{cc}:{cat}:0", style="primary")]),
        )

    buckets = lzt.group_by_duration(items or [])
    bucket = next((b for b in buckets if b["key"] == dur_key), None)
    cname = "All Countries" if is_all else country_name_for(cc)
    cflag = "👑" if is_all else flag_for(cc)

    if not bucket or not bucket["items"]:
        return await safe_edit(
            cq,
            f"{cflag} <b>{esc(cname)}</b>\n{SEP}\n<i>This duration bucket is sold out or updated. Tap Refresh below:</i>",
            KB(
                [B("🔄 Refresh Stock", f"s2:dur:{cc}:{cat}:0:r", style="success"), B("⬅️ All Durations", f"s2:dur:{cc}:{cat}:0", style="primary")],
            ),
        )

    b_items = bucket["items"]
    per = 8
    pages = max(1, math.ceil(len(b_items) / per))
    page = max(0, min(page, pages - 1))
    slice_items = b_items[page * per : (page + 1) * per]

    back_cb = f"s2:dl:{cc}:{cat}:{dur_key}:{page}"
    now = time.time()
    summary_lines = []
    rows = []
    for it in slice_items:
        _S2_LIST_CACHE[f"{cq.from_user.id}:{it['item_id']}"] = (now, {**it, "_back_cb": back_cb})
        prem_short = it.get("premium_short") or "Prem"
        prem_lbl = it.get("premium_label") or "Active 👑"
        stars_b = f"⭐{it['stars']}" if it["stars"] > 0 else ""
        stars_txt = f" · ⭐{it['stars']}" if it["stars"] > 0 else ""
        c_short = it["country_name"][:14]
        summary_lines.append(
            f"• {it['flag']} <b>{esc(it['country_name'])}</b> — 👑 {esc(prem_lbl)}{stars_txt} — <b>{fmt_inr(it['my_price'])}</b>"
        )
        rows.append(
            [B(f"{it['flag']} {c_short} · 👑{prem_short}{stars_b} · {fmt_inr(it['my_price'])}", f"s2:view:{it['item_id']}", style="success")]
        )

    if pages > 1:
        nav = []
        if page > 0:
            nav.append(B("⬅️ Prev", f"s2:dl:{cc}:{cat}:{dur_key}:{page - 1}"))
        nav.append(B(f"📄 {page + 1}/{pages}", "noop"))
        if page + 1 < pages:
            nav.append(B("Next ➡️", f"s2:dl:{cc}:{cat}:{dur_key}:{page + 1}"))
        rows.append(nav)

    rows.append([B("⬅️ All Durations", f"s2:dur:{cc}:{cat}:0", style="primary"), B("🔄 Refresh", f"s2:dur:{cc}:{cat}:0:r", style="success")])
    rows.append([B("🌍 By Country", "s2:cty:0"), B("🏠 Main Menu", "home:main")])

    await safe_edit(
        cq,
        f"👑 <b>{esc(bucket['label'])} — {cflag} {esc(cname)} ({bucket['count']} acc)</b>\n{SEP}\n"
        + "\n".join(summary_lines)
        + "\n\n<i>Tap any account below to view details &amp; buy with Phone + OTP Login:</i>",
        KB(*rows),
    )


@router.callback_query(F.data.startswith("s2:dur:"))
async def cb_s2_durations(cq: CallbackQuery) -> None:
    parts = cq.data.split(":")
    cc = parts[2] if len(parts) > 2 else "ALL"
    cat = parts[3] if len(parts) > 3 else "all"
    page = max(0, int(parts[4])) if len(parts) > 4 and parts[4].isdigit() else 0
    refresh = len(parts) > 5 and parts[5] == "r"
    try:
        await cq.answer("⏳ Refreshing Premium stock..." if refresh else "⏳ Loading Premium durations...")
    except Exception:
        pass
    await _render_s2_durations(cq, cc=cc, cat=cat, page=page, refresh=refresh)


@router.callback_query(F.data.startswith("s2:dl:"))
async def cb_s2_duration_list(cq: CallbackQuery) -> None:
    parts = cq.data.split(":")
    cc = parts[2] if len(parts) > 2 else "ALL"
    cat = parts[3] if len(parts) > 3 else "all"
    dur_key = parts[4] if len(parts) > 4 else "unknown"
    page = max(0, int(parts[5])) if len(parts) > 5 and parts[5].isdigit() else 0
    try:
        await cq.answer()
    except Exception:
        pass
    await _render_s2_duration_items(cq, cc=cc, cat=cat, dur_key=dur_key, page=page)


async def _render_s2_listings(cq: CallbackQuery, cc: str = "ALL", page: int = 1, cat: str = "all") -> None:
    if not lzt.is_configured():
        back_cb = "home:main" if db.get_setting("panel_premium_only", True) else "store:servers"
        return await safe_edit(
            cq,
            f"👑 <b>Connected Panel — Premium Store</b>\n{SEP}\n"
            "<i>Connected Panel API is not configured yet. Admin can set <code>LSZ_API_TOKEN</code> in Railway Variables or /admin → 🌐 Connected Panel.</i>",
            KB([B("↩️ Back", back_cb)]),
        )

    prem_only = bool(db.get_setting("panel_premium_only", True))
    is_all = cc.upper() == "ALL"
    items, total, has_next, err = await lzt.premium_listings(
        page=page,
        cc="" if is_all else cc,
        cat=cat,
        force_premium=prem_only or cat == "premium",
    )
    cname = "All Countries" if is_all else country_name_for(cc)
    cflag = "👑" if is_all else flag_for(cc)

    if err:
        return await safe_edit(
            cq,
            f"{cflag} <b>{esc(cname)}</b> — Connected Panel\n{SEP}\n❌ <code>{esc(err)}</code>",
            KB([B("🌍 By Country", "s2:cty:0", style="primary"), B("🏠 Main Menu", "home:main")]),
        )
    if not items:
        rows_empty = [[B("🔄 Refresh", f"s2:lst:{cc}:1:all", style="primary"), B("🌍 By Country", "s2:cty:0", style="primary")]]
        if not is_all:
            rows_empty.append([B("👑 All Countries Premium", "s2:lst:ALL:1:all", style="success")])
        rows_empty.append([B("↩️ Main Menu", "home:main")])
        return await safe_edit(
            cq,
            f"{cflag} <b>{esc(cname)} — 👑 Premium Stock</b>\n{SEP}\n<i>No live Telegram Premium accounts matched right now. Tap Refresh or pick another country.</i>",
            KB(*rows_empty),
        )

    now = time.time()
    mixed_back = f"s2:lst:{cc}:{page}:{cat}"
    for it in items:
        _S2_LIST_CACHE[f"{cq.from_user.id}:{it['item_id']}"] = (now, {**it, "_back_cb": mixed_back})

    rows = [
        [
            B("👑 All" + (" ✓" if cat in ("all", "premium") else ""), f"s2:lst:{cc}:1:all", style="primary"),
            B("🛡 No-Spam" + (" ✓" if cat == "nonspam" else ""), f"s2:lst:{cc}:1:nonspam", style="primary"),
            B("⭐ +Stars" + (" ✓" if cat == "star" else ""), f"s2:lst:{cc}:1:star", style="primary"),
        ],
        [
            B("👑 By Days", f"s2:dur:{cc}:{cat}:0", style="success"),
            B("🌍 By Country", "s2:cty:0", style="primary"),
            B("🔄 Refresh", f"s2:lst:{cc}:{page}:{cat}", style="primary"),
        ],
    ]
    summary_lines = []
    for it in items[:8]:
        prem_short = it.get("premium_short") or "Prem"
        prem_lbl = it.get("premium_label") or "Active 👑"
        stars_b = f"⭐{it['stars']}" if it["stars"] > 0 else ""
        stars_txt = f" · ⭐{it['stars']}" if it["stars"] > 0 else ""
        c_short = it["country_name"][:14]
        summary_lines.append(
            f"• {it['flag']} <b>{esc(it['country_name'])}</b> — 👑 {esc(prem_lbl)}{stars_txt} — <b>{fmt_inr(it['my_price'])}</b>"
        )
        rows.append(
            [B(f"{it['flag']} {c_short} · 👑{prem_short}{stars_b} · {fmt_inr(it['my_price'])}", f"s2:view:{it['item_id']}", style="success")]
        )
    nav = []
    if page > 1:
        nav.append(B("⬅️ Prev", f"s2:lst:{cc}:{page - 1}:{cat}"))
    nav.append(B(f"📄 Page {page}", "noop"))
    if has_next:
        nav.append(B("Next ➡️", f"s2:lst:{cc}:{page + 1}:{cat}"))
    rows.append(nav)
    if not is_all:
        rows.append([B("👑 All Countries Premium", "s2:lst:ALL:1:all", style="primary"), B("🏠 Main Menu", "home:main")])
    else:
        rows.append([B("↩️ Main Menu", "home:main")])
    await safe_edit(
        cq,
        f"{cflag} <b>{esc(cname)} — Live Premium Stock ({total:,})</b>\n{SEP}\n"
        + "\n".join(summary_lines)
        + "\n\n<i>Tap any account below to view full details &amp; buy with Phone + OTP Login:</i>",
        KB(*rows),
    )


@router.callback_query(F.data.startswith("s2:lst:"))
async def cb_s2_listings(cq: CallbackQuery) -> None:
    _, _, cc, page_s, cat = cq.data.split(":")
    page = max(1, int(page_s))
    try:
        await cq.answer("⏳ Fetching live Premium accounts...")
    except Exception:
        pass
    await _render_s2_listings(cq, cc=cc, page=page, cat=cat)


@router.callback_query(F.data.startswith("s2:view:"))
async def cb_s2_view(cq: CallbackQuery) -> None:
    iid = int(cq.data.split(":", 2)[2])
    cached = _S2_LIST_CACHE.get(f"{cq.from_user.id}:{iid}")
    if not cached:
        return await cq.answer("Listing expired — please refresh listings.", show_alert=True)
    it = cached[1]
    await cq.answer()
    bal = db.get_balance(cq.from_user.id)
    orig_price = round(float(it["my_price"]), 2)
    final_price, disc_amt, tier = db.apply_vip_discount(cq.from_user.id, orig_price)
    spam_txt = esc(it["spam"]) if it.get("spam") else "Check on login"
    prem_txt = esc(it.get("premium_label") or ("Active 👑" if it["premium"] else "No"))
    price_line = (
        f"• <b>Price:</b> <s>{fmt_inr(orig_price)}</s> <b>{fmt_inr(final_price)}</b> <i>({vip_badge(tier)} -{fmt_inr(disc_amt)})</i>"
        if disc_amt > 0
        else f"• <b>Price:</b> <b>{fmt_inr(orig_price)}</b>"
    )
    text = (
        f"👑 <b>TELEGRAM PREMIUM ACCOUNT</b>\n{SEP}\n"
        f"<blockquote>"
        f"• <b>Item:</b> {esc(it['title'])}\n"
        f"• <b>Country:</b> {it['flag']} <b>{esc(it['country_name'])}</b>\n"
        f"• <b>Premium Validity:</b> 👑 <b>{prem_txt}</b>\n"
        f"• <b>Stars:</b> ⭐ {it['stars']} | <b>Spam:</b> {spam_txt}\n"
        f"• <b>Listing ID:</b> <code>{it['item_id']}</code>\n"
        f"{price_line}\n"
        f"• <b>Your Balance:</b> <b>{fmt_inr(bal)}</b>"
        f"</blockquote>\n\n"
        "<i>Instant delivery with Phone Number, 2FA Password &amp; Live OTP Login Code.</i>"
    )
    back_cb = it.get("_back_cb") or f"s2:dur:{it['country_code']}:all:0"
    kb = KB(
        [B(f"⚡️ Instant Buy — {fmt_inr(final_price)}", f"s2:buy:{iid}", style="success")],
        [B("💳 Deposit Funds", "dep:start", style="primary"), B("👑 VIP Discount", "vip:home", style="primary")],
        [B("⬅️ Back", back_cb), B("👑 All Durations", "s2:dur:ALL:all:0")],
    )
    await safe_edit(cq, text, kb)


@router.callback_query(F.data.startswith("s2:buy:"))
async def cb_s2_buy(cq: CallbackQuery) -> None:
    iid = int(cq.data.split(":", 2)[2])
    cached = _S2_LIST_CACHE.get(f"{cq.from_user.id}:{iid}")
    if not cached:
        return await cq.answer("Listing expired — please reopen it.", show_alert=True)
    it = cached[1]
    orig_price = round(float(it["my_price"]), 2)
    price, _disc, _tier = db.apply_vip_discount(cq.from_user.id, orig_price)
    if not db.charge_wallet(cq.from_user.id, price):
        return await cq.answer(tr(_lang(cq.from_user.id), "low_bal"), show_alert=True)
    await cq.answer("⏳ Buying Premium account...")

    ok, res, err = await lzt.buy_item(iid, it["lzt_price"])
    if not ok or not res:
        db.credit_wallet(cq.from_user.id, price, refund=True)
        return await safe_edit(
            cq,
            f"❌ <b>Purchase Failed — Refunded!</b>\n{SEP}\n"
            f"Reason: <code>{esc(err)}</code>\n"
            f"<b>{fmt_inr(price)}</b> has been refunded to your wallet.",
            KB([B("⬅️ Back to Durations", "s2:dur:ALL:all:0", style="primary")]),
        )

    prem_lbl = res.get("premium_label") if res.get("premium_days") is not None else (it.get("premium_label") or "Active 👑")
    country_name = it["country_name"] if it["country_name"] != "Global" else (res.get("country") or "Global")
    country_code = it["country_code"] if it["country_code"] != "GL" else (res.get("country_code") or "GL")
    cflag = flag_for(country_code) if country_code != "GL" else it["flag"]

    creds = f"Country: {country_name}\nPremium: {prem_lbl}\nPhone: {res['phone']}"
    if res.get("password"):
        creds += f"\n2FA Password: {res['password']}"
    if res.get("raw") and res["raw"] not in creds:
        creds += f"\nInfo: {res['raw']}"
    order = db.create_order(
        user_id=cq.from_user.id,
        server="s2",
        item_ref=f"lzt:{iid}",
        country_code=country_code,
        country_name=country_name,
        title=f"{country_name} ({it.get('premium_short') or 'Prem'})",
        price=price,
        credentials=creds,
    )
    new_bal = db.get_balance(cq.from_user.id)
    pw_line = f"\n🔑 <b>2FA Password:</b> <code>{esc(res['password'])}</code>" if res.get("password") else ""
    text = (
        f"🎉 <b>PREMIUM ACCOUNT DELIVERED #{order['id']}</b>\n{SEP}\n"
        f"• <b>Country:</b> {cflag} <b>{esc(country_name)}</b>\n"
        f"• <b>Premium Validity:</b> 👑 <b>{esc(prem_lbl)}</b>\n"
        f"• <b>Paid:</b> <b>{fmt_inr(price)}</b>\n"
        f"• <b>Remaining Balance:</b> {fmt_inr(new_bal)}\n\n"
        f"📱 <b>Phone Number:</b> <code>{esc(res['phone'])}</code>{pw_line}\n\n"
        "<b>How to Login:</b>\n"
        "1. Open Telegram app &amp; enter the Phone Number above.\n"
        "2. Tap <b>📩 Get OTP Login Code</b> below to receive your OTP.\n"
        "3. Enter OTP (and 2FA Password if shown) to complete login ✅"
    )
    kb = KB(
        [B("📩 Get OTP Login Code", f"s2:otp:{iid}", style="success")],
        [B("🛍 My Orders", "home:orders:0", style="primary"), B("🏠 Main Menu", "home:main")],
    )
    await safe_edit(cq, text, kb)
    await _notify_logs(
        cq.bot,
        f"🛒 <b>New Premium Order #{order['id']}</b>\n"
        f"• Buyer: <code>{cq.from_user.id}</code> ({esc(cq.from_user.full_name)})\n"
        f"• Country: {it['flag']} {esc(it['country_name'])}\n"
        f"• Amount: <b>{fmt_inr(price)}</b>",
    )


async def _handle_otp_request(cq: CallbackQuery, iid: int, refresh: bool = False) -> None:
    await cq.answer("⏳ Checking Telegram OTP...")
    status, code, pw, phone, msg = await lzt.get_login_bundle(iid)
    kb = KB(
        [B("🔄 Refresh OTP Code", f"s2:otp_ref:{iid}", style="success")],
        [B("🛍 My Orders", "home:orders:0", style="primary")],
    )
    phone_line = f"\n📱 <b>Phone:</b> <code>{esc(phone)}</code>" if phone else ""
    pw_line = f"\n🔑 <b>2FA Password:</b> <code>{esc(pw)}</code>" if pw else ""

    if status == "ok":
        body = (
            f"📩 <b>TELEGRAM LOGIN READY</b>\n{SEP}\n"
            f"🔢 <b>OTP Code:</b> <code>{esc(code)}</code>"
            f"{phone_line}{pw_line}\n\n"
            "<i>Tap the code above to copy and paste it into Telegram!</i>"
        )
    else:
        body = (
            f"📩 <b>TELEGRAM LOGIN OTP</b>\n{SEP}\n"
            f"{esc(msg)}{phone_line}{pw_line}\n\n"
            "<i>First enter the Phone Number in Telegram app, then tap <b>🔄 Refresh OTP Code</b> below.</i>"
        )

    if refresh:
        await safe_edit(cq, body, kb)
    else:
        await cq.message.answer(body, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("s2:otp:"))
async def cb_s2_otp(cq: CallbackQuery) -> None:
    iid = int(cq.data.split(":", 2)[2])
    await _handle_otp_request(cq, iid, refresh=False)


@router.callback_query(F.data.startswith("s2:otp_ref:"))
async def cb_s2_otp_ref(cq: CallbackQuery) -> None:
    iid = int(cq.data.split(":", 2)[2])
    await _handle_otp_request(cq, iid, refresh=True)
