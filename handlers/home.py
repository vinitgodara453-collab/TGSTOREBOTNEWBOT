"""Main Menu (/start), Wallet, My Orders, Live Sales, Language selector, and Force-Join verify."""
import math

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

import db
import receiver_db
from flags import flag_for
from i18n import tr
from utils import B, KB, SEP, check_force_join, esc, fmt_dt, fmt_inr, normalize_support, safe_edit, vip_badge

router = Router()

_BANNER_CACHE: dict[str, str] = {"file_id": ""}


def _lang(uid: int) -> str:
    return db.get_user_lang(uid)


async def build_home(user_id: int, full_name: str):
    lang = _lang(user_id)
    bal = db.get_balance(user_id)
    sup_url = normalize_support(db.get_setting("support_link", ""))
    bot_title = str(db.get_setting("bot_title", "TG_X_STOREZBOT"))
    tier, _exp, disc_pct = db.get_user_vip(user_id)
    ord_cnt = db.get_user_order_count(user_id)
    sm = db.get_sales_summary()
    prem_only = bool(db.get_setting("panel_premium_only", True))
    mode_lbl = "👑 Premium Only" if prem_only else "🌐 Multi-Server"
    disc_line = f"\n💎 <b>VIP Discount:</b> <b>{disc_pct:g}% OFF</b> auto-applied" if disc_pct > 0 else ""

    text = (
        f"⚡️ <b>{esc(bot_title)} · TERMINAL</b>\n"
        f"{SEP}\n"
        f"👋 <b>Welcome, {esc(full_name or 'User')}</b>\n\n"
        f"<blockquote>"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
        f"👑 <b>Rank:</b> <b>{vip_badge(tier)}</b>\n"
        f"👛 <b>Balance:</b> <b>{fmt_inr(bal)}</b>\n"
        f"📦 <b>My Orders:</b> <code>{ord_cnt}</code>  |  ✅ <b>Store Sold:</b> <code>{sm['total_orders']:,}</code>\n"
        f"🚀 <b>Mode:</b> {mode_lbl}{disc_line}"
        f"</blockquote>\n\n"
        f"<i>{tr(lang, 'welcome_sub')}</i>\n"
        f"<i>{tr(lang, 'select_opt')}</i>"
    )
    rows = [
        [B("🛒 Buy Accounts", "store:servers", style="primary")],
        [B("📥 ꜱᴇʟʟ ᴀᴄᴄᴏᴜɴᴛ", "rcv:sell", style="success"), B("💵 ʀᴀᴛᴇ ʟɪꜱᴛ", "rcv:rates", style="primary")],
        [B("📋 ᴍʏ ʟɪꜱᴛɪɴɢꜱ", "rcv:listings", style="primary"), B("💸 ᴡɪᴛʜᴅʀᴀᴡ", "rcv:claim", style="success")],
        [B("❓ ʜᴏᴡ ɪᴛ ᴡᴏʀᴋꜱ", "rcv:how", style="primary"), B("📜 ᴘᴀʏᴏᴜᴛꜱ", "rcv:whist", style="primary")],
        [B("👛 Wallet", "home:wallet", style="success"), B("💳 Add Funds", "dep:start", style="success")],
        [B("📦 My Orders", "home:orders:0", style="primary"), B("📊 Live Sales", "home:sales", style="primary")],
        [B("👑 VIP Club", "vip:home", style="success"), B("🏆 Top Users", "lb:orders", style="primary")],
        [B("🎫 My Tickets", "tkt:home", style="primary"), B("🎁 Redeem Code", "promo:home", style="success")],
        [B("🤝 Refer & Earn", "ref:home", style="primary"), B("💼 Reseller", "res:home", style="success")],
        [B("⚙️ Settings", "home:settings", style="primary"), B("🆘 Support", url=sup_url, style="danger") if sup_url else B("🌐 Language", "home:lang", style="primary")],
    ]
    if db.is_admin(user_id):
        open_t = db.count_open_tickets()
        rcv_st = receiver_db.get_receiver_stats()
        rcv_p = rcv_st["pending_listings"] + rcv_st["pending_withdrawals"]
        badges = []
        if open_t:
            badges.append(f"{open_t}🎫")
        if rcv_p:
            badges.append(f"{rcv_p}📥")
        t_lbl = f" ({' · '.join(badges)})" if badges else ""
        rows.append([B(f"⚡️ Admin Panel{t_lbl}", "adm:home", style="danger")])
    return text, KB(*rows)


def build_join_prompt(lang: str = "en"):
    chs = db.get_setting("force_channels", []) or []
    rows = []
    for idx, ch in enumerate(chs, start=1):
        url = str(ch.get("url") or "").strip()
        if url:
            rows.append([B(f"📢 Join {str(ch.get('title') or f'Channel {idx}')[:22]}", url=url, style="primary")])
    rows.append([B(tr(lang, "btn_verify"), "verify_join", style="success")])
    text = (
        f"{tr(lang, 'verify_title')}\n{SEP}\n"
        f"<blockquote>{tr(lang, 'verify_body')}</blockquote>"
    )
    return text, KB(*rows)


async def send_home(target: CallbackQuery | Message, user_id: int, full_name: str) -> None:
    text, kb = await build_home(user_id, full_name)
    banner_fid = str(db.get_setting("banner_file_id", "") or "")
    if isinstance(target, Message) and banner_fid:
        try:
            await target.answer_photo(banner_fid, caption=text, reply_markup=kb, parse_mode="HTML")
            return
        except Exception:
            pass
    await safe_edit(target, text, kb)


@router.message(CommandStart())
async def cmd_start(msg: Message, state: FSMContext, command: CommandObject = None) -> None:
    await state.clear()
    args = (command.args if command else "") or ""
    if args.startswith("ref_") and args[4:].isdigit():
        ref_id = int(args[4:])
        if db.attach_referrer(msg.from_user.id, ref_id):
            try:
                await msg.bot.send_message(
                    ref_id,
                    f"🎉 <b>New Referral Joined!</b>\n"
                    f"• User: <b>{esc(msg.from_user.full_name)}</b> (<code>{msg.from_user.id}</code>)\n"
                    f"<i>You will automatically earn commission whenever their deposit is approved!</i>",
                    parse_mode="HTML",
                )
            except Exception:
                pass
    try:
        clr = await msg.answer(".", reply_markup=ReplyKeyboardRemove())
        await clr.delete()
    except Exception:
        pass
    await send_home(msg, msg.from_user.id, msg.from_user.full_name)


@router.message(Command("wallet"))
async def cmd_wallet(msg: Message) -> None:
    u = db.get_user(msg.from_user.id) or {}
    tier, _exp, disc_pct = db.get_user_vip(msg.from_user.id)
    rt = receiver_db.get_user_receiver_totals(msg.from_user.id)
    text = (
        f"👛 <b>MY WALLET</b>\n{SEP}\n"
        f"<blockquote>"
        f"🆔 <b>ID:</b> <code>{msg.from_user.id}</code>\n"
        f"👑 <b>Rank:</b> {vip_badge(tier)} ({disc_pct:g}% off)\n"
        f"💰 <b>Balance:</b> <b>{fmt_inr(u.get('balance', 0))}</b>\n"
        f"📥 <b>Total Deposited:</b> {fmt_inr(u.get('total_deposited', 0))}\n"
        f"💸 <b>Total Spent:</b> {fmt_inr(u.get('total_spent', 0))}\n"
        f"💵 <b>Seller Earned:</b> {fmt_inr(rt['earned'])}  |  <b>Withdrawn:</b> {fmt_inr(rt['withdrawn'])}"
        f"</blockquote>"
    )
    await msg.answer(
        text,
        parse_mode="HTML",
        reply_markup=KB(
            [B("💳 Add Funds", "dep:start", style="success"), B("💸 ᴡɪᴛʜᴅʀᴀᴡ", "rcv:claim", style="success")],
            [B("📋 ᴍʏ ʟɪꜱᴛɪɴɢꜱ", "rcv:listings", style="primary"), B("🎁 Redeem Code", "promo:home", style="primary")],
            [B("🏠 Main Menu", "home:main")],
        ),
    )


@router.message(Command("orders"))
async def cmd_orders(msg: Message) -> None:
    rows_db, total = db.list_user_orders(msg.from_user.id, page=0, per_page=6)
    if not rows_db:
        return await msg.answer(
            f"📦 <b>MY ORDERS</b>\n{SEP}\n<i>No orders yet.</i>",
            parse_mode="HTML",
            reply_markup=KB([B("🛒 Buy Accounts", "store:servers", style="primary")]),
        )
    kb_rows = [
        [B(f"#{o['id']} · {flag_for(o['country_code'])} {o['title'][:18]} · {fmt_inr(o['price'])}", f"home:ord:{o['id']}", style="primary")]
        for o in rows_db
    ]
    kb_rows.append([B("🏠 Main Menu", "home:main")])
    await msg.answer(f"📦 <b>MY ORDERS ({total})</b>\n{SEP}\n<i>Tap any order to view credentials & OTP:</i>", parse_mode="HTML", reply_markup=KB(*kb_rows))


# ==================== ⚙️ Settings Menu ====================

@router.callback_query(F.data == "home:settings")
async def cb_settings(cq: CallbackQuery) -> None:
    await cq.answer()
    u = db.get_user(cq.from_user.id) or {}
    lang = _lang(cq.from_user.id)
    tier, exp, pct = db.get_user_vip(cq.from_user.id)
    notif = bool(u.get("notif_enabled", 1))
    lang_lbl = {"en": "English 🇬🇧", "hn": "Hinglish 🇮🇳", "hi": "हिंदी 🇮🇳"}.get(lang, "English 🇬🇧")
    text = (
        f"⚙️ <b>USER SETTINGS</b>\n{SEP}\n"
        f"<blockquote>"
        f"🆔 <b>User ID:</b> <code>{cq.from_user.id}</code>\n"
        f"👑 <b>VIP Rank:</b> {vip_badge(tier)} ({pct:g}% OFF)\n"
        f"📅 <b>VIP Expiry:</b> {fmt_dt(exp) if exp else '—'}\n"
        f"🌐 <b>Language:</b> {lang_lbl}\n"
        f"🔔 <b>Notifications:</b> {'🟢 ON' if notif else '🔴 OFF'}"
        f"</blockquote>"
    )
    kb = KB(
        [B(f"🔔 Notifications: {'ON' if notif else 'OFF'}", "home:notif_tog", style="success" if notif else "danger")],
        [B("🌐 Change Language", "home:lang", style="primary"), B("👑 VIP Club", "vip:home", style="success")],
        [B("🎫 My Tickets", "tkt:home", style="primary"), B("🎁 Redeem Code", "promo:home", style="primary")],
        [B("↩️ Main Menu", "home:main")],
    )
    await safe_edit(cq, text, kb)


@router.callback_query(F.data == "home:notif_tog")
async def cb_notif_toggle(cq: CallbackQuery) -> None:
    u = db.get_user(cq.from_user.id) or {}
    new_val = not bool(u.get("notif_enabled", 1))
    db.set_user_notif(cq.from_user.id, new_val)
    await cq.answer("🔔 Notifications ON" if new_val else "🔕 Notifications OFF")
    await cb_settings(cq)


@router.callback_query(F.data == "home:main")
async def cb_home(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    await send_home(cq, cq.from_user.id, cq.from_user.full_name)


@router.callback_query(F.data == "verify_join")
async def cb_verify_join(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    chs = db.get_setting("force_channels", []) or []
    ok = await check_force_join(cq.bot, cq.from_user.id, chs)
    if not ok:
        return await cq.answer("❌ Please join all required channels first!", show_alert=True)
    await cq.answer("✅ Verified! Welcome!")
    await send_home(cq, cq.from_user.id, cq.from_user.full_name)


# ==================== Language Selector ====================

@router.callback_query(F.data == "home:lang")
async def cb_lang(cq: CallbackQuery) -> None:
    await cq.answer()
    lang = _lang(cq.from_user.id)
    kb = KB(
        [B("🇬🇧 English" + (" ✅" if lang == "en" else ""), "lang:set:en", style="primary")],
        [B("🇮🇳 Hinglish" + (" ✅" if lang == "hn" else ""), "lang:set:hn", style="primary")],
        [B("🇮🇳 हिंदी (Hindi)" + (" ✅" if lang == "hi" else ""), "lang:set:hi", style="primary")],
        [B(tr(lang, "btn_back"), "home:main")],
    )
    await safe_edit(cq, tr(lang, "lang_title"), kb)


@router.callback_query(F.data.startswith("lang:set:"))
async def cb_lang_set(cq: CallbackQuery) -> None:
    code = cq.data.split(":", 2)[2]
    db.set_user_lang(cq.from_user.id, code)
    await cq.answer(tr(code, "lang_saved"), show_alert=True)
    await send_home(cq, cq.from_user.id, cq.from_user.full_name)


# ==================== My Wallet ====================

@router.callback_query(F.data == "home:wallet")
async def cb_wallet(cq: CallbackQuery) -> None:
    await cq.answer()
    u = db.get_user(cq.from_user.id) or {}
    lang = _lang(cq.from_user.id)
    rt = receiver_db.get_user_receiver_totals(cq.from_user.id)
    deps = db.list_user_deposits(cq.from_user.id, limit=3)
    dep_lines = []
    for d in deps:
        ic = "✅" if d["status"] == "approved" else ("❌" if d["status"] == "rejected" else "⏳")
        dep_lines.append(f"• {ic} {fmt_inr(d['amount'])} — <i>{d['status'].title()}</i> ({fmt_dt(d['created_at'])})")
    dep_block = "\n".join(dep_lines) if dep_lines else "<i>No recent deposits yet.</i>"
    txs = receiver_db.list_wallet_tx(cq.from_user.id, limit=3)
    tx_lines = []
    for t in txs:
        sign = "+" if float(t["amount"]) >= 0 else "-"
        tx_lines.append(f"• {sign}{fmt_inr(abs(float(t['amount'])))} — <i>{esc(t['note'])}</i>")
    tx_block = "\n\n<b>Recent Receiver Ledger:</b>\n" + "\n".join(tx_lines) if tx_lines else ""
    text = (
        f"{tr(lang, 'wallet_title')}\n{SEP}\n"
        f"• <b>User ID:</b> <code>{cq.from_user.id}</code>\n"
        f"• <b>Available Balance:</b> <b>{fmt_inr(u.get('balance', 0))}</b>\n"
        f"• <b>Total Deposited:</b> {fmt_inr(u.get('total_deposited', 0))}\n"
        f"• <b>Total Spent:</b> {fmt_inr(u.get('total_spent', 0))}\n"
        f"• <b>Seller Earned:</b> {fmt_inr(rt['earned'])}  |  <b>Withdrawn:</b> {fmt_inr(rt['withdrawn'])}\n\n"
        f"<b>Recent Deposits:</b>\n{dep_block}{tx_block}"
    )
    kb = KB(
        [B("💳 Deposit Funds (UPI)", "dep:start", style="success"), B("💸 ᴡɪᴛʜᴅʀᴀᴡ", "rcv:claim", style="success")],
        [B("📋 ᴍʏ ʟɪꜱᴛɪɴɢꜱ", "rcv:listings", style="primary"), B("📜 ᴘᴀʏᴏᴜᴛꜱ", "rcv:whist", style="primary")],
        [B(tr(lang, "btn_orders"), "home:orders:0", style="primary"), B(tr(lang, "btn_back"), "home:main")],
    )
    await safe_edit(cq, text, kb)


# ==================== My Orders ====================

@router.callback_query(F.data.startswith("home:orders:"))
async def cb_orders(cq: CallbackQuery) -> None:
    await cq.answer()
    page = max(0, int(cq.data.split(":", 2)[2]))
    lang = _lang(cq.from_user.id)
    rows_db, total = db.list_user_orders(cq.from_user.id, page=page, per_page=6)
    if not rows_db:
        return await safe_edit(
            cq,
            f"{tr(lang, 'orders_title')}\n{SEP}\n{tr(lang, 'no_orders')}",
            KB([B(tr(lang, "btn_purchase"), "store:servers", style="primary")], [B(tr(lang, "btn_back"), "home:main")]),
        )
    kb_rows = []
    lines = []
    for o in rows_db:
        fl = flag_for(o["country_code"]) if o["country_code"] else "📱"
        srv_lbl = {"s1": "S1", "s2": "S2", "s3": "S3"}.get(o["server"], "S1")
        lines.append(f"• <b>#{o['id']}</b> [{srv_lbl}] {fl} {esc(o['title'][:22])} — <b>{fmt_inr(o['price'])}</b>")
        kb_rows.append([B(f"#{o['id']} · {fl} {o['title'][:18]} · {fmt_inr(o['price'])}", f"home:ord:{o['id']}", style="primary")])

    pages = max(1, math.ceil(total / 6))
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", f"home:orders:{page - 1}"))
    if page + 1 < pages:
        nav.append(B("Next ➡️", f"home:orders:{page + 1}"))
    if nav:
        kb_rows.append(nav)
    kb_rows.append([B(tr(lang, "btn_back"), "home:main")])
    text = f"{tr(lang, 'orders_title')} ({total})\n{SEP}\n" + "\n".join(lines) + f"\n\n<i>Page {page + 1}/{pages} — tap an order to view login details.</i>"
    await safe_edit(cq, text, KB(*kb_rows))


@router.callback_query(F.data.startswith("home:ord:"))
async def cb_order_detail(cq: CallbackQuery) -> None:
    oid = int(cq.data.split(":", 2)[2])
    o = db.get_order(oid)
    if not o or (o["user_id"] != cq.from_user.id and not db.is_admin(cq.from_user.id)):
        return await cq.answer("Order not found.", show_alert=True)
    await cq.answer()
    srv_name = {"s1": "Server 1 [Main Server]", "s2": "Connected Panel [Premium]", "s3": "Server 3 [Budget Acc]"}.get(o["server"], o["server"])
    creds_lines = [ln.strip() for ln in str(o["credentials"] or "").splitlines() if ln.strip()]
    parsed_creds = []
    for ln in creds_lines:
        if ":" in ln:
            k, v = ln.split(":", 1)
            parsed_creds.append(f"• <b>{esc(k.strip())}:</b> <code>{esc(v.strip())}</code>")
        else:
            parsed_creds.append(f"<code>{esc(ln)}</code>")
    creds_block = "\n".join(parsed_creds) if parsed_creds else f"<pre>{esc(o['credentials'])}</pre>"

    text = (
        f"🧾 <b>ORDER #{o['id']}</b>\n{SEP}\n"
        f"• <b>Source:</b> {srv_name}\n"
        f"• <b>Country:</b> {flag_for(o['country_code'])} {esc(o['country_name'])}\n"
        f"• <b>Price:</b> <b>{fmt_inr(o['price'])}</b>\n"
        f"• <b>Status:</b> {esc(o['status'].title())}\n"
        f"• <b>Date:</b> {fmt_dt(o['created_at'])}\n\n"
        f"<b>Login Credentials (tap to copy):</b>\n{creds_block}"
    )
    rows = []
    if o["server"] == "s2" and str(o["item_ref"]).startswith("lzt:"):
        iid = o["item_ref"].split(":", 1)[1]
        rows.append([B("📩 Get OTP Login Code", f"s2:otp:{iid}", style="success")])
    rows.append([B("⬅️ Back to Orders", "home:orders:0")])
    await safe_edit(cq, text, KB(*rows))


# ==================== Live Sales ====================

@router.callback_query(F.data == "home:sales")
async def cb_sales(cq: CallbackQuery) -> None:
    await cq.answer()
    lang = _lang(cq.from_user.id)
    sm = db.get_sales_summary()
    bot_title = str(db.get_setting("bot_title", "TG_X_STOREZBOT"))
    prem_only = bool(db.get_setting("panel_premium_only", True))
    top_lines = [
        f"  {i}. {flag_for(c['country_code'])} {esc(c['country_name'])} — <b>{c['cnt']} sold</b>"
        for i, c in enumerate(sm["top_countries"], start=1)
    ]
    rec_lines = [
        f"• #{r['id']} · 👑 · {flag_for(r['country_code'])} {esc(r['country_name'])} · <b>{fmt_inr(r['price'])}</b>"
        for r in sm["recent"]
    ]
    stock_block = (
        "• <b>Store Mode:</b> 👑 Connected Panel (Premium Only Live)\n\n"
        if prem_only
        else (
            f"• <b>Server 1 Stock:</b> {sm['s1_stock']} available\n"
            f"• <b>Server 3 Stock:</b> {sm['s3_stock']} available\n\n"
        )
    )
    text = (
        f"{tr(lang, 'sales_title')} — {esc(bot_title)}\n{SEP}\n"
        f"• <b>Total Delivered:</b> <b>{sm['total_orders']:,}</b> accounts\n"
        f"{stock_block}"
        f"<b>Top Countries:</b>\n" + ("\n".join(top_lines) if top_lines else "  <i>No completed orders yet.</i>") + "\n\n"
        f"<b>Recent Completed Orders:</b>\n" + ("\n".join(rec_lines) if rec_lines else "  <i>Sales will appear here in real time.</i>")
    )
    kb = KB(
        [B(tr(lang, "btn_purchase"), "store:servers", style="primary")],
        [B("🔄 Refresh", "home:sales", style="success"), B(tr(lang, "btn_back"), "home:main")],
    )
    await safe_edit(cq, text, kb)


@router.callback_query(F.data == "noop")
async def cb_noop(cq: CallbackQuery) -> None:
    await cq.answer()
