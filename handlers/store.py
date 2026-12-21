"""Choose a Server (exact Screenshot 2 layout) + Server 1, Server 2 (LZT live), and Server 3 purchase flows."""
import math
import time
from typing import Any

from aiogram import F, Router
from aiogram.types import CallbackQuery

import db
import lzt
from flags import country_name_for, flag_for
from i18n import tr
from utils import B, KB, SEP, chunk, esc, fmt_inr, safe_edit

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

@router.callback_query(F.data == "store:servers")
async def cb_servers(cq: CallbackQuery) -> None:
    try:
        await cq.answer()
    except Exception:
        pass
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
        rows.append([B(tr(lang, "btn_s2"), "s2:cty:0", style="primary")])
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


# ==================== Server 2 [Stable Acc] — Live LZT/LSZ Market ====================

@router.callback_query(F.data.startswith("s2:cty:"))
async def cb_s2_countries(cq: CallbackQuery) -> None:
    page = max(0, int(cq.data.split(":", 2)[2]))
    try:
        await cq.answer()
    except Exception:
        pass
    if not lzt.is_configured():
        return await safe_edit(
            cq,
            f"🖥 <b>Server 2 [Stable Acc]</b>\n{SEP}\n"
            "<i>Server 2 API is not configured yet. Admin can set <code>LSZ_API_TOKEN</code> in Railway Variables or /admin → Server 2.</i>",
            KB([B("⬅️ Choose Server", "store:servers")]),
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
        btns.append(B(f"{flag_for(cc)} {country_name_for(cc)[:12]}{tag}", f"s2:lst:{cc}:1:all", style="primary"))
    rows = chunk(btns, 2)
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", f"s2:cty:{page - 1}"))
    nav.append(B(f"📄 {page + 1}/{pages}", "noop"))
    if page + 1 < pages:
        nav.append(B("Next ➡️", f"s2:cty:{page + 1}"))
    rows.append(nav)
    rows.append([B("⬅️ Choose Server", "store:servers")])
    await safe_edit(
        cq,
        f"🖥 <b>Server 2 [Stable Acc]</b> — A–Z Countries ({len(codes)})\n{SEP}\n<i>Select a country to view live listings:</i>",
        KB(*rows),
    )


@router.callback_query(F.data.startswith("s2:lst:"))
async def cb_s2_listings(cq: CallbackQuery) -> None:
    _, _, cc, page_s, cat = cq.data.split(":")
    page = max(1, int(page_s))
    try:
        await cq.answer("⏳ Fetching live listings...")
    except Exception:
        pass
    items, total, has_next, err = await lzt.country_listings(cc, page=page, cat=cat)
    cname = country_name_for(cc)
    if err:
        return await safe_edit(
            cq,
            f"{flag_for(cc)} <b>{esc(cname)}</b> — Server 2\n{SEP}\n❌ <code>{esc(err)}</code>",
            KB([B("⬅️ Countries", "s2:cty:0")]),
        )
    if not items:
        return await safe_edit(
            cq,
            f"{flag_for(cc)} <b>{esc(cname)}</b> — Server 2\n{SEP}\n<i>No matching live listings found right now.</i>",
            KB([B("🔄 All Accounts", f"s2:lst:{cc}:1:all", style="primary")], [B("⬅️ Countries", "s2:cty:0")]),
        )

    now = time.time()
    for it in items:
        _S2_LIST_CACHE[f"{cq.from_user.id}:{it['item_id']}"] = (now, it)

    rows = [
        [
            B("All" + (" ✓" if cat == "all" else ""), f"s2:lst:{cc}:1:all"),
            B("No-Spam" + (" ✓" if cat == "nonspam" else ""), f"s2:lst:{cc}:1:nonspam"),
            B("Premium" + (" ✓" if cat == "premium" else ""), f"s2:lst:{cc}:1:premium"),
        ]
    ]
    for it in items[:8]:
        badges = ("⭐" if it["stars"] > 0 else "") + ("👑" if it["premium"] else "")
        rows.append(
            [B(f"{flag_for(cc)} {badges}{it['title'][:18]} · {fmt_inr(it['my_price'])}", f"s2:view:{it['item_id']}", style="success")]
        )
    nav = []
    if page > 1:
        nav.append(B("⬅️ Prev", f"s2:lst:{cc}:{page - 1}:{cat}"))
    nav.append(B(f"Page {page}", "noop"))
    if has_next:
        nav.append(B("Next ➡️", f"s2:lst:{cc}:{page + 1}:{cat}"))
    rows.append(nav)
    rows.append([B("⬅️ Countries", "s2:cty:0")])
    await safe_edit(
        cq,
        f"{flag_for(cc)} <b>{esc(cname)}</b> — Server 2 Live ({total:,} total)\n{SEP}\n<i>Tap an account to review &amp; buy instantly:</i>",
        KB(*rows),
    )


@router.callback_query(F.data.startswith("s2:view:"))
async def cb_s2_view(cq: CallbackQuery) -> None:
    iid = int(cq.data.split(":", 2)[2])
    cached = _S2_LIST_CACHE.get(f"{cq.from_user.id}:{iid}")
    if not cached:
        return await cq.answer("Listing expired — please refresh country listings.", show_alert=True)
    it = cached[1]
    await cq.answer()
    bal = db.get_balance(cq.from_user.id)
    text = (
        f"🖥 <b>Server 2 [Stable Acc]</b>\n{SEP}\n"
        f"• <b>Item:</b> {esc(it['title'])}\n"
        f"• <b>Country:</b> {it['flag']} {esc(it['country_name'])}\n"
        f"• <b>Listing ID:</b> <code>{it['item_id']}</code>\n"
        f"• <b>Premium:</b> {'Yes 👑' if it['premium'] else 'No'} | <b>Stars:</b> {it['stars']}\n"
        f"• <b>Price:</b> <b>{fmt_inr(it['my_price'])}</b>\n"
        f"• <b>Your Balance:</b> {fmt_inr(bal)}"
    )
    kb = KB(
        [B(f"✅ Instant Buy — {fmt_inr(it['my_price'])}", f"s2:buy:{iid}", style="success")],
        [B("💳 Deposit Funds", "dep:start", style="primary")],
        [B("⬅️ Back", f"s2:lst:{it['country_code']}:1:all")],
    )
    await safe_edit(cq, text, kb)


@router.callback_query(F.data.startswith("s2:buy:"))
async def cb_s2_buy(cq: CallbackQuery) -> None:
    iid = int(cq.data.split(":", 2)[2])
    cached = _S2_LIST_CACHE.get(f"{cq.from_user.id}:{iid}")
    if not cached:
        return await cq.answer("Listing expired — please reopen it.", show_alert=True)
    it = cached[1]
    price = round(float(it["my_price"]), 2)
    if not db.charge_wallet(cq.from_user.id, price):
        return await cq.answer(tr(_lang(cq.from_user.id), "low_bal"), show_alert=True)
    await cq.answer("⏳ Purchasing account...")

    ok, res, err = await lzt.buy_item(iid, it["lzt_price"])
    if not ok or not res:
        db.credit_wallet(cq.from_user.id, price, refund=True)
        return await safe_edit(
            cq,
            f"❌ <b>Purchase Failed — Refunded!</b>\n{SEP}\n"
            f"Reason: <code>{esc(err)}</code>\n"
            f"<b>{fmt_inr(price)}</b> has been refunded to your wallet.",
            KB([B("⬅️ Back to Listings", f"s2:lst:{it['country_code']}:1:all", style="primary")]),
        )

    creds = f"Phone: {res['phone']}"
    if res.get("password"):
        creds += f"\n2FA Password: {res['password']}"
    if res.get("raw"):
        creds += f"\nRaw: {res['raw']}"
    order = db.create_order(
        user_id=cq.from_user.id,
        server="s2",
        item_ref=f"lzt:{iid}",
        country_code=it["country_code"],
        country_name=it["country_name"],
        title=it["title"],
        price=price,
        credentials=creds,
    )
    new_bal = db.get_balance(cq.from_user.id)
    text = (
        f"🎉 <b>ORDER DELIVERED #{order['id']}</b>\n{SEP}\n"
        f"• <b>Country:</b> {it['flag']} {esc(it['country_name'])}\n"
        f"• <b>Paid:</b> <b>{fmt_inr(price)}</b>\n"
        f"• <b>Remaining Balance:</b> {fmt_inr(new_bal)}\n\n"
        f"<b>Account Details:</b>\n<pre>{esc(creds)}</pre>\n"
        "<i>Request login code in Telegram, then tap <b>Get OTP Login Code</b> below.</i>"
    )
    kb = KB(
        [B("📩 Get OTP Login Code", f"s2:otp:{iid}", style="success")],
        [B("🛍 My Orders", "home:orders:0", style="primary"), B("🏠 Main Menu", "home:main")],
    )
    await safe_edit(cq, text, kb)
    await _notify_logs(
        cq.bot,
        f"🛒 <b>New Order #{order['id']} (S2 LIVE)</b>\n"
        f"• Buyer: <code>{cq.from_user.id}</code> ({esc(cq.from_user.full_name)})\n"
        f"• Country: {it['flag']} {esc(it['country_name'])}\n"
        f"• Amount: <b>{fmt_inr(price)}</b>",
    )


@router.callback_query(F.data.startswith("s2:otp:"))
async def cb_s2_otp(cq: CallbackQuery) -> None:
    iid = int(cq.data.split(":", 2)[2])
    await cq.answer("Checking OTP code...")
    status, code, pw, msg = await lzt.get_login_code(iid)
    if status == "ok":
        extra = f"\n🔑 <b>2FA Password:</b> <code>{esc(pw)}</code>" if pw else ""
        return await cq.message.answer(
            f"📩 <b>Telegram Login Code</b>\n{SEP}\n• <b>OTP:</b> <code>{esc(code)}</code>{extra}",
            parse_mode="HTML",
        )
    await cq.message.answer(esc(msg), parse_mode="HTML")
