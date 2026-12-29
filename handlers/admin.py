"""Admin Panel: dashboard, deposit approval, S1/S3 stock, S2 LSZ marketplace (owner-only token), country pricing, user balances, settings, broadcast."""
import asyncio
import math

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

import child_manager
import db
import receiver_db
import lzt
from flags import country_name_for, flag_for
from utils import B, KB, SEP, chunk, esc, fmt_dt, fmt_inr, mask_secret, safe_edit, vip_badge

router = Router()


class AdmState(StatesGroup):
    add_stock = State()
    lsz_token = State()
    lsz_url = State()
    lsz_extra = State()
    lsz_pct = State()
    cty_price = State()
    user_search = State()
    credit_amt = State()
    debit_amt = State()
    upi_id = State()
    qr_photo = State()
    banner_photo = State()
    support_url = State()
    add_fjoin = State()
    broadcast = State()
    reseller_fee = State()
    reseller_tut = State()
    tkt_reply = State()
    vip_user = State()
    promo_create = State()


def _is_adm(ev) -> bool:
    u = getattr(ev, "from_user", None)
    return bool(u and db.is_admin(u.id))


def _is_owner(ev) -> bool:
    u = getattr(ev, "from_user", None)
    return bool(u and db.is_owner(u.id))


async def _del(msg: Message) -> None:
    try:
        await msg.delete()
    except Exception:
        pass


async def render_admin_home(target: CallbackQuery | Message) -> None:
    st = db.get_global_stats()
    open_t = db.count_open_tickets()
    rcv_st = receiver_db.get_receiver_stats()
    rcv_pend = rcv_st["pending_listings"] + rcv_st["pending_withdrawals"]
    maint = "🔴 ON" if db.get_setting("maintenance", False) else "🟢 OFF"
    bot_title = str(db.get_setting("bot_title", "TG_X_STOREZBOT"))
    text = (
        f"⚙️ <b>ADMIN PANEL — {esc(bot_title)}</b>\n{SEP}\n"
        f"• <b>Users:</b> {st['total_users']:,} | <b>Total Wallet:</b> {fmt_inr(st['total_balance'])}\n"
        f"• <b>Delivered Orders:</b> {st['total_orders']:,}\n"
        f"• <b>Pending Deposits:</b> <b>{st['pending_deposits']}</b> | <b>Open Tickets:</b> <b>{open_t}</b>\n"
        f"• <b>Receiver Queue:</b> <b>{rcv_st['pending_listings']}</b> listings | <b>{rcv_st['pending_withdrawals']}</b> payouts\n"
        f"• <b>Stock:</b> S1: {st['s1_stock']} | S3: {st['s3_stock']} | <b>Resellers:</b> {st.get('total_resellers', 0)}\n"
        f"• <b>Maintenance:</b> {maint}"
    )
    kb = KB(
        [B(f"💳 Pending Deposits ({st['pending_deposits']})", "adm:deps", style="success"), B(f"🎫 Tickets ({open_t})", "adm:tkts", style="primary")],
        [B("👑 VIP Manager", "adm:vip", style="success"), B("🎁 Promo Codes", "adm:promos", style="success")],
        [B("📦 S1 Stock (Main)", "adm:stk:s1:0", style="primary"), B("📦 S3 Stock (Budget)", "adm:stk:s3:0", style="primary")],
        [B("🌐 S2 Marketplace", "adm:s2", style="primary"), B("🌍 Country Prices", "adm:cty:0", style="success")],
        [B(f"📥 Receiver Desk ({rcv_pend})", "rcvadm:home", style="success"), B("💼 Reseller Program", "adm:res", style="primary")],
        [B("👥 User Balances", "adm:users:0", style="primary")],
        [B("💳 UPI & QR", "adm:pay", style="primary"), B("🔐 Force Join", "adm:fjoin", style="primary")],
        [B("📢 Broadcast", "adm:bc", style="primary"), B("🖼 Welcome Banner", "adm:banner")],
        [B("🆘 Support Link", "adm:sup"), B(f"🔧 Maint: {maint}", "adm:maint", style="danger")],
        [B("↩️ Main Menu", "home:main")],
    )
    await safe_edit(target, text, kb)


@router.message(Command("admin"))
async def cmd_admin(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    await state.clear()
    await render_admin_home(msg)


@router.callback_query(F.data == "adm:home")
async def cb_admin_home(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    await render_admin_home(cq)


@router.callback_query(F.data == "adm:maint")
async def cb_maint(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    cur = bool(db.get_setting("maintenance", False))
    db.set_setting("maintenance", not cur)
    await cq.answer(f"Maintenance {'ON' if not cur else 'OFF'}")
    await render_admin_home(cq)


# ==================== Deposit Approvals ====================

@router.callback_query(F.data == "adm:deps")
async def cb_deps(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    try:
        await cq.answer()
    except Exception:
        pass
    deps = db.list_pending_deposits()
    if not deps:
        return await safe_edit(
            cq,
            f"💳 <b>PENDING DEPOSITS</b>\n{SEP}\n<i>All clear — no pending requests.</i>",
            KB([B("⬅️ Admin Home", "adm:home")]),
        )
    d = deps[0]
    u = db.get_user(d["user_id"]) or {}
    text = (
        f"💳 <b>DEPOSIT #{d['id']} ({len(deps)} pending)</b>\n{SEP}\n"
        f"• <b>User:</b> {esc(u.get('name') or 'User')} (<code>{d['user_id']}</code>)\n"
        f"• <b>Amount:</b> <b>{fmt_inr(d['amount'])}</b>\n"
        f"• <b>UTR / Ref:</b> <code>{esc(d['utr'] or 'Screenshot')}</code>"
    )
    kb = KB(
        [B("✅ Approve & Credit", f"adm:dep_ok:{d['id']}", style="success"), B("❌ Reject", f"adm:dep_no:{d['id']}", style="danger")],
        [B("⬅️ Admin Home", "adm:home")],
    )
    await safe_edit(cq, text, kb)


@router.callback_query(F.data.startswith("adm:dep_ok:"))
async def cb_dep_ok(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    did = int(cq.data.split(":", 2)[2])
    d = db.review_deposit_atomic(did, approved=True, admin_id=cq.from_user.id)
    if not d:
        return await cq.answer("Already processed.", show_alert=True)
    await cq.answer("✅ Approved & credited!", show_alert=True)
    new_bal = db.get_balance(d["user_id"])
    try:
        await cq.bot.send_message(
            d["user_id"],
            f"🎉 <b>DEPOSIT APPROVED (#{did})</b>\n{SEP}\n"
            f"• <b>Added:</b> <b>{fmt_inr(d['amount'])}</b>\n"
            f"• <b>New Balance:</b> <b>{fmt_inr(new_bal)}</b>",
            parse_mode="HTML",
            reply_markup=KB([B("📲 Purchase Accounts", "store:servers", style="primary")]),
        )
    except Exception:
        pass
    ref_id = d.get("_ref_id")
    ref_bonus = float(d.get("_ref_bonus") or 0.0)
    if ref_id and ref_bonus > 0:
        try:
            ref_bal = db.get_balance(int(ref_id))
            await cq.bot.send_message(
                int(ref_id),
                f"🤝 <b>REFERRAL COMMISSION CREDITED!</b>\n{SEP}\n"
                f"• <b>Earned:</b> <b>+{fmt_inr(ref_bonus)}</b>\n"
                f"• <b>From Deposit:</b> #{did} ({fmt_inr(d['amount'])})\n"
                f"• <b>New Balance:</b> <b>{fmt_inr(ref_bal)}</b>",
                parse_mode="HTML",
                reply_markup=KB([B("👛 My Wallet", "home:wallet", style="success")]),
            )
        except Exception:
            pass
    await cb_deps(cq)


@router.callback_query(F.data.startswith("adm:dep_no:"))
async def cb_dep_no(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    did = int(cq.data.split(":", 2)[2])
    d = db.review_deposit_atomic(did, approved=False, admin_id=cq.from_user.id)
    if not d:
        return await cq.answer("Already processed.", show_alert=True)
    await cq.answer("❌ Deposit rejected.")
    try:
        await cq.bot.send_message(
            d["user_id"],
            f"❌ Your deposit request <b>#{did}</b> ({fmt_inr(d['amount'])}) could not be verified.\nContact support if needed.",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await cb_deps(cq)


# ==================== Stock Manager (Server 1 & Server 3) ====================

@router.callback_query(F.data.startswith("adm:stk:"))
async def cb_adm_stk(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    _, _, srv, page_s = cq.data.split(":")
    page = max(0, int(page_s))
    items, total = db.list_available_stock(srv, page=page, per_page=6)
    label = "Server 1 [Main Server]" if srv == "s1" else "Server 3 [Budget Acc]"
    rows = [[B("➕ Add Account", f"adm:sadd:{srv}", style="success")]]
    for it in items:
        rows.append([B(f"🗑 {flag_for(it['country_code'])} {it['title'][:18]} · {fmt_inr(it['price'])}", f"adm:sdel:{srv}:{it['id']}", style="danger")])
    pages = max(1, math.ceil(total / 6))
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", f"adm:stk:{srv}:{page - 1}"))
    if page + 1 < pages:
        nav.append(B("Next ➡️", f"adm:stk:{srv}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([B("⬅️ Admin Home", "adm:home")])
    await safe_edit(cq, f"📦 <b>{label} Stock</b> ({total} available)\n{SEP}\n<i>Tap an item to delete it, or add a new account below:</i>", KB(*rows))


@router.callback_query(F.data.startswith("adm:sadd:"))
async def cb_adm_sadd(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    srv = cq.data.split(":", 2)[2]
    await cq.answer()
    await state.set_state(AdmState.add_stock)
    await state.set_data({"srv": srv})
    await safe_edit(
        cq,
        f"➕ <b>Add Stock ({srv.upper()})</b>\n{SEP}\n"
        "Send details in this 1-line format (separated by <code>|</code>):\n"
        "<code>CC | Title | Price | Phone | Login/2FA/Session</code>\n\n"
        "Example:\n<code>IN | India Fresh TG | 45 | +919876543210 | 2FA: Pass123</code>",
        KB([B("❌ Cancel", f"adm:stk:{srv}:0", style="danger")]),
    )


@router.message(StateFilter(AdmState.add_stock), F.text, ~F.text.startswith("/"))
async def msg_adm_sadd(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    srv = (await state.get_data()).get("srv") or "s1"
    parts = [p.strip() for p in msg.text.split("|", 4)]
    if len(parts) < 4:
        return await msg.answer("❌ Use format: <code>CC | Title | Price | Phone | LoginInfo</code>", parse_mode="HTML")
    cc, title, price_s, phone = parts[0].upper(), parts[1], parts[2], parts[3]
    login_info = parts[4] if len(parts) >= 5 else f"Phone: {phone}"
    try:
        price = round(float(price_s.replace("₹", "").strip()), 2)
        assert price > 0
    except Exception:
        return await msg.answer("❌ Price must be a positive number.")
    await state.clear()
    await _del(msg)
    it = db.add_stock(srv, cc, country_name_for(cc), title, login_info, price, phone=phone)
    await msg.answer(
        f"✅ Added to <b>{srv.upper()}</b>: {flag_for(cc)} {esc(it['title'])} — <b>{fmt_inr(price)}</b>",
        parse_mode="HTML",
        reply_markup=KB([B("📦 View Stock", f"adm:stk:{srv}:0", style="primary")]),
    )


@router.callback_query(F.data.startswith("adm:sdel:"))
async def cb_adm_sdel(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    _, _, srv, sid_s = cq.data.split(":")
    ok = db.delete_stock_item(int(sid_s))
    await cq.answer("Deleted." if ok else "Already sold/removed.")
    # Re-render stock page cleanly
    cq_data_orig = cq.data
    items, total = db.list_available_stock(srv, page=0, per_page=6)
    label = "Server 1 [Main Server]" if srv == "s1" else "Server 3 [Budget Acc]"
    rows = [[B("➕ Add Account", f"adm:sadd:{srv}", style="success")]]
    for it in items:
        rows.append([B(f"🗑 {flag_for(it['country_code'])} {it['title'][:18]} · {fmt_inr(it['price'])}", f"adm:sdel:{srv}:{it['id']}", style="danger")])
    rows.append([B("⬅️ Admin Home", "adm:home")])
    await safe_edit(cq, f"📦 <b>{label} Stock</b> ({total} available)\n{SEP}\n<i>Tap an item to delete it, or add a new account below:</i>", KB(*rows))


# ==================== Server 2 Marketplace (Owner-only token security) ====================

@router.callback_query(F.data == "adm:s2")
async def cb_adm_s2(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    url, tok, _rate = db.get_lsz_config()
    extra = db.get_lsz_extra_inr()
    pct = db.get_lsz_profit_pct()
    prem_only = bool(db.get_setting("panel_premium_only", True))
    my_only = bool(db.get_setting("panel_my_items_only", False))
    min_d = int(db.get_setting("panel_min_premium_days", 15))
    short_d = int(db.get_setting("panel_short_max_days", 2))
    short_p = float(db.get_setting("panel_short_max_price_inr", 20.0))
    text = (
        f"🌐 <b>Connected Panel Settings</b>\n{SEP}\n"
        f"• <b>Store Mode:</b> {'👑 Premium Accounts Only (Panel Only)' if prem_only else 'All Servers (S1/S2/S3)'}\n"
        f"• <b>Panel Scope:</b> {'👤 My Panel Items Only' if my_only else '🌐 All Panel Premium Stock'}\n"
        f"• <b>Validity Filter:</b> &gt;{min_d} days left, OR 1–{short_d} days ≤ ₹{short_p:g}\n"
        f"• <b>API URL:</b> <code>{esc(url)}</code>\n"
        f"• <b>Token:</b> <code>{mask_secret(tok)}</code>\n"
        f"• <b>Profit %:</b> {pct:g}%\n"
        f"• <b>Flat Markup:</b> +{fmt_inr(extra)}\n\n"
        "<i>Token updates are strictly restricted to the primary Owner for security.</i>"
    )
    rows = [
        [B(f"👑 Premium Only: {'ON ✅' if prem_only else 'OFF'}", "adm:s2_prem", style="success" if prem_only else "danger")],
        [B(f"📦 Scope: {'My Items Only' if my_only else 'All Panel'}", "adm:s2_scope", style="primary")],
        [B("➕ Flat Markup (₹)", "adm:s2_extra", style="primary"), B("📈 Profit %", "adm:s2_pct", style="primary")],
        [B("🌍 Country Prices", "adm:cty:0", style="success"), B("🔄 Check Balance", "adm:s2_chk", style="primary")],
    ]
    if _is_owner(cq):
        rows.insert(0, [B("🔑 Set Panel Token (Owner)", "adm:s2_tok", style="danger"), B("🌐 Set API URL", "adm:s2_url", style="primary")])
    rows.append([B("⬅️ Admin Home", "adm:home")])
    await safe_edit(cq, text, KB(*rows))


@router.callback_query(F.data == "adm:s2_prem")
async def cb_s2_prem_toggle(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    cur = bool(db.get_setting("panel_premium_only", True))
    db.set_setting("panel_premium_only", not cur)
    await cq.answer(f"Connected Panel Premium-Only: {'ON' if not cur else 'OFF'}", show_alert=True)
    await cb_adm_s2(cq, state)


@router.callback_query(F.data == "adm:s2_scope")
async def cb_s2_scope_toggle(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    cur = bool(db.get_setting("panel_my_items_only", False))
    db.set_setting("panel_my_items_only", not cur)
    await cq.answer("Scope: My Panel Items Only" if not cur else "Scope: All Panel Premium Stock", show_alert=True)
    await cb_adm_s2(cq, state)


@router.callback_query(F.data == "adm:s2_tok")
async def cb_s2_tok(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_owner(cq):
        return await cq.answer("🔒 Primary Owner only!", show_alert=True)
    await cq.answer()
    await state.set_state(AdmState.lsz_token)
    await safe_edit(cq, "Send your new <b>LSZ / LZT Market API Token</b> (your message will be deleted immediately):", KB([B("❌ Cancel", "adm:s2", style="danger")]))


@router.message(StateFilter(AdmState.lsz_token), F.text, ~F.text.startswith("/"))
async def msg_s2_tok(msg: Message, state: FSMContext) -> None:
    if not _is_owner(msg):
        return
    tok = msg.text.strip()
    await _del(msg)
    await state.clear()
    ok, bal, cur, err = await lzt.get_balance(token=tok)
    db.set_setting("lsz_api_token", tok)
    note = f"💰 Live balance: <b>{bal:g} {cur}</b>" if ok else f"⚠️ Saved, check note: <code>{esc(err)}</code>"
    await msg.answer(f"✅ Token updated securely.\n{note}", parse_mode="HTML", reply_markup=KB([B("🌐 S2 Settings", "adm:s2", style="primary")]))


@router.callback_query(F.data == "adm:s2_url")
async def cb_s2_url(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_owner(cq):
        return await cq.answer("🔒 Primary Owner only!", show_alert=True)
    await cq.answer()
    await state.set_state(AdmState.lsz_url)
    await safe_edit(cq, "Send Server 2 API base URL (default: <code>https://prod-api.lzt.market</code>):", KB([B("❌ Cancel", "adm:s2", style="danger")]))


@router.message(StateFilter(AdmState.lsz_url), F.text, ~F.text.startswith("/"))
async def msg_s2_url(msg: Message, state: FSMContext) -> None:
    if not _is_owner(msg):
        return
    url = msg.text.strip().rstrip("/")
    if not url.startswith(("https://", "http://")):
        return await msg.answer("❌ URL must start with https://")
    db.set_setting("lsz_api_url", url)
    await state.clear()
    await msg.answer(f"✅ API URL saved: <code>{esc(url)}</code>", parse_mode="HTML", reply_markup=KB([B("🌐 S2 Settings", "adm:s2", style="primary")]))


@router.callback_query(F.data == "adm:s2_extra")
async def cb_s2_extra(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.lsz_extra)
    await safe_edit(cq, "Send flat markup in ₹ to add on top of Server 2 live cost (e.g. <code>30</code>):", KB([B("❌ Cancel", "adm:s2", style="danger")]))


@router.message(StateFilter(AdmState.lsz_extra), F.text, ~F.text.startswith("/"))
async def msg_s2_extra(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    try:
        v = round(float(msg.text.replace("₹", "").strip()), 2)
        assert 0 <= v <= 10000
    except Exception:
        return await msg.answer("❌ Send a number between 0 and 10000.")
    db.set_setting("lsz_extra_inr", v)
    await state.clear()
    await msg.answer(f"✅ Flat markup set to <b>+{fmt_inr(v)}</b>.", parse_mode="HTML", reply_markup=KB([B("🌐 S2 Settings", "adm:s2", style="primary")]))


@router.callback_query(F.data == "adm:s2_pct")
async def cb_s2_pct(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.lsz_pct)
    await safe_edit(cq, "Send profit % for Server 2 (e.g. <code>10</code>):", KB([B("❌ Cancel", "adm:s2", style="danger")]))


@router.message(StateFilter(AdmState.lsz_pct), F.text, ~F.text.startswith("/"))
async def msg_s2_pct(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    try:
        v = round(float(msg.text.replace("%", "").strip()), 2)
        assert 0 <= v <= 1000
    except Exception:
        return await msg.answer("❌ Send a number between 0 and 1000.")
    db.set_setting("lsz_profit_pct", v)
    await state.clear()
    await msg.answer(f"✅ Profit % set to <b>{v:g}%</b>.", parse_mode="HTML", reply_markup=KB([B("🌐 S2 Settings", "adm:s2", style="primary")]))


@router.callback_query(F.data == "adm:s2_chk")
async def cb_s2_chk(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    await cq.answer("Checking...")
    ok, bal, cur, err = await lzt.get_balance()
    if ok:
        await cq.message.answer(f"✅ Server 2 Live Balance: <b>{bal:g} {cur}</b>", parse_mode="HTML")
    else:
        await cq.message.answer(f"❌ Check failed: <code>{esc(err)}</code>", parse_mode="HTML")


# ==================== Per-Country Custom Pricing (A–Z) ====================

@router.callback_query(F.data.startswith("adm:cty:"))
async def cb_adm_cty(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    page = max(0, int(cq.data.split(":", 2)[2]))
    codes = await lzt.get_all_country_codes()
    c_prices = db.get_all_country_prices()
    per = 14
    pages = max(1, math.ceil(len(codes) / per))
    page = min(page, pages - 1)
    btns = []
    for cc in codes[page * per : (page + 1) * per]:
        cp = c_prices.get(cc)
        tag = f" {fmt_inr(cp)}" if cp else ""
        btns.append(B(f"{flag_for(cc)} {country_name_for(cc)[:12]}{tag}", f"adm:cp:{cc}", style="success" if cp else "primary"))
    rows = chunk(btns, 2)
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", f"adm:cty:{page - 1}"))
    nav.append(B(f"{page + 1}/{pages}", "noop"))
    if page + 1 < pages:
        nav.append(B("Next ➡️", f"adm:cty:{page + 1}"))
    rows.append(nav)
    rows.append([B("⬅️ Admin Home", "adm:home")])
    await safe_edit(cq, f"🌍 <b>Per-Country Pricing (Server 2)</b>\n{SEP}\n<i>Custom set: {len(c_prices)} countries. Tap any country to set/reset its ₹ price:</i>", KB(*rows))


@router.callback_query(F.data.startswith("adm:cp:"))
async def cb_adm_cp(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    cc = cq.data.split(":", 2)[2].upper()
    await cq.answer()
    await state.set_state(AdmState.cty_price)
    await state.set_data({"cc": cc})
    cur = db.get_country_price(cc)
    await safe_edit(
        cq,
        f"🌍 <b>{flag_for(cc)} {esc(country_name_for(cc))} ({cc})</b>\n"
        f"Current custom price: <b>{fmt_inr(cur) if cur else 'Auto (cost + markup)'}</b>\n\n"
        "Send fixed price in ₹ (or send <code>0</code> to reset to Auto):",
        KB([B("❌ Cancel", "adm:cty:0", style="danger")]),
    )


@router.message(StateFilter(AdmState.cty_price), F.text, ~F.text.startswith("/"))
async def msg_adm_cp(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    cc = (await state.get_data()).get("cc")
    if not cc:
        await state.clear()
        return await msg.answer("❌ Session expired.")
    try:
        v = round(float(msg.text.replace("₹", "").strip()), 2)
        assert v >= 0
    except Exception:
        return await msg.answer("❌ Send a valid number (0 to reset).")
    db.set_country_price(cc, None if v == 0 else v)
    await state.clear()
    txt = f"reset to Auto" if v == 0 else f"set to <b>{fmt_inr(v)}</b>"
    await msg.answer(f"✅ {flag_for(cc)} <b>{esc(country_name_for(cc))}</b> price {txt}.", parse_mode="HTML", reply_markup=KB([B("🌍 Country Prices", "adm:cty:0", style="primary")]))


# ==================== User Balances & Search ====================

@router.callback_query(F.data.startswith("adm:users:"))
async def cb_adm_users(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    page = max(0, int(cq.data.split(":", 2)[2]))
    ul, total = db.list_users_by_balance(page=page, per_page=8)
    lines = [f"• <b>{esc(u['name'][:18])}</b> (<code>{u['user_id']}</code>) — <b>{fmt_inr(u['balance'])}</b>" for u in ul]
    rows = [[B(f"🔎 Search User", "adm:usearch", style="primary")]]
    for u in ul:
        rows.append([B(f"{u['name'][:16]} · {fmt_inr(u['balance'])}", f"adm:u:{u['user_id']}")])
    pages = max(1, math.ceil(total / 8))
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", f"adm:users:{page - 1}"))
    if page + 1 < pages:
        nav.append(B("Next ➡️", f"adm:users:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([B("⬅️ Admin Home", "adm:home")])
    await safe_edit(cq, f"👥 <b>User Balances</b> ({total})\n{SEP}\n" + ("\n".join(lines) or "<i>No users yet.</i>"), KB(*rows))


@router.callback_query(F.data == "adm:usearch")
async def cb_adm_usearch(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.user_search)
    await safe_edit(cq, "Send <b>User ID</b>, <code>@username</code>, or Name:", KB([B("❌ Cancel", "adm:users:0", style="danger")]))


@router.message(StateFilter(AdmState.user_search), F.text, ~F.text.startswith("/"))
async def msg_adm_usearch(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    await state.clear()
    found = db.search_users(msg.text.strip())
    if not found:
        return await msg.answer("❌ No users found.", reply_markup=KB([B("⬅️ Users", "adm:users:0")]))
    rows = [[B(f"{u['name'][:18]} · {fmt_inr(u['balance'])} ({u['user_id']})", f"adm:u:{u['user_id']}", style="primary")] for u in found[:10]]
    rows.append([B("⬅️ Users", "adm:users:0")])
    await msg.answer(f"Found <b>{len(found)}</b> user(s):", parse_mode="HTML", reply_markup=KB(*rows))


async def _render_user(target: CallbackQuery | Message, uid: int) -> None:
    u = db.get_user(uid)
    if not u:
        return await safe_edit(target, "❌ User not found.")
    text = (
        f"👤 <b>USER #{uid}</b>\n{SEP}\n"
        f"• <b>Name:</b> {esc(u['name'])}\n"
        f"• <b>Username:</b> @{esc(u['username'] or 'N/A')}\n"
        f"• <b>Balance:</b> <b>{fmt_inr(u['balance'])}</b>\n"
        f"• <b>Deposited:</b> {fmt_inr(u['total_deposited'])} | <b>Spent:</b> {fmt_inr(u['total_spent'])}\n"
        f"• <b>Status:</b> {'🚫 BANNED' if u['is_banned'] else '✅ Active'}"
    )
    ban_btn = B("🔓 Unban", f"adm:uban:{uid}:0", style="success") if u["is_banned"] else B("🚫 Ban", f"adm:uban:{uid}:1", style="danger")
    kb = KB(
        [B("➕ Add Balance", f"adm:uadd:{uid}", style="success"), B("➖ Deduct", f"adm:udeb:{uid}", style="danger")],
        [ban_btn, B("⬅️ Users", "adm:users:0")],
    )
    await safe_edit(target, text, kb)


@router.callback_query(F.data.startswith("adm:u:"))
async def cb_adm_u(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await _render_user(cq, int(cq.data.split(":", 2)[2]))


@router.callback_query(F.data.startswith("adm:uadd:"))
async def cb_adm_uadd(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    uid = int(cq.data.split(":", 2)[2])
    await cq.answer()
    await state.set_state(AdmState.credit_amt)
    await state.set_data({"uid": uid})
    await safe_edit(cq, f"Send ₹ amount to <b>CREDIT</b> to user <code>{uid}</code>:", KB([B("❌ Cancel", f"adm:u:{uid}", style="danger")]))


@router.message(StateFilter(AdmState.credit_amt), F.text, ~F.text.startswith("/"))
async def msg_adm_uadd(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    uid = int((await state.get_data()).get("uid") or 0)
    try:
        amt = round(float(msg.text.replace("₹", "").strip()), 2)
        assert amt > 0
    except Exception:
        return await msg.answer("❌ Enter a positive number.")
    await state.clear()
    db.credit_wallet(uid, amt, is_deposit=True)
    await msg.answer(f"✅ Credited <b>{fmt_inr(amt)}</b> to <code>{uid}</code>. New balance: <b>{fmt_inr(db.get_balance(uid))}</b>", parse_mode="HTML", reply_markup=KB([B("👤 View User", f"adm:u:{uid}")]))


@router.callback_query(F.data.startswith("adm:udeb:"))
async def cb_adm_udeb(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    uid = int(cq.data.split(":", 2)[2])
    await cq.answer()
    await state.set_state(AdmState.debit_amt)
    await state.set_data({"uid": uid})
    await safe_edit(cq, f"Send ₹ amount to <b>DEDUCT</b> from user <code>{uid}</code>:", KB([B("❌ Cancel", f"adm:u:{uid}", style="danger")]))


@router.message(StateFilter(AdmState.debit_amt), F.text, ~F.text.startswith("/"))
async def msg_adm_udeb(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    uid = int((await state.get_data()).get("uid") or 0)
    try:
        amt = round(float(msg.text.replace("₹", "").strip()), 2)
        assert amt > 0
    except Exception:
        return await msg.answer("❌ Enter a positive number.")
    await state.clear()
    ok = db.debit_wallet_admin(uid, amt)
    if not ok:
        return await msg.answer("❌ User does not have enough balance.", reply_markup=KB([B("👤 View User", f"adm:u:{uid}")]))
    await msg.answer(f"✅ Deducted <b>{fmt_inr(amt)}</b> from <code>{uid}</code>. New balance: <b>{fmt_inr(db.get_balance(uid))}</b>", parse_mode="HTML", reply_markup=KB([B("👤 View User", f"adm:u:{uid}")]))


@router.callback_query(F.data.startswith("adm:uban:"))
async def cb_adm_uban(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    _, _, uid_s, flag_s = cq.data.split(":")
    uid = int(uid_s)
    db.set_user_banned(uid, flag_s == "1")
    await cq.answer("Updated.")
    await _render_user(cq, uid)


# ==================== UPI / QR / Banner / Support / Force Join / Broadcast ====================

@router.callback_query(F.data == "adm:pay")
async def cb_adm_pay(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    upi = str(db.get_setting("upi_id", "") or "")
    qr = "✅ Custom QR uploaded" if db.get_setting("qr_file_id", "") else "Auto-generated from UPI ID"
    await safe_edit(
        cq,
        f"💳 <b>UPI &amp; QR Settings</b>\n{SEP}\n• <b>UPI ID:</b> <code>{esc(upi or 'NOT SET')}</code>\n• <b>QR:</b> {qr}",
        KB([B("✏️ Set UPI ID", "adm:supi", style="primary"), B("🖼 Upload QR", "adm:sqr", style="primary")], [B("🗑 Clear QR", "adm:cqr", style="danger")], [B("⬅️ Admin Home", "adm:home")]),
    )


@router.callback_query(F.data == "adm:supi")
async def cb_supi(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.upi_id)
    await safe_edit(cq, "Send new UPI ID (e.g. <code>name@fam</code>):", KB([B("❌ Cancel", "adm:pay", style="danger")]))


@router.message(StateFilter(AdmState.upi_id), F.text, ~F.text.startswith("/"))
async def msg_supi(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    upi = msg.text.strip()
    if "@" not in upi:
        return await msg.answer("❌ Invalid UPI ID.")
    db.set_setting("upi_id", upi)
    await state.clear()
    await msg.answer(f"✅ UPI ID saved: <code>{esc(upi)}</code>", parse_mode="HTML", reply_markup=KB([B("💳 UPI Settings", "adm:pay")]))


@router.callback_query(F.data == "adm:sqr")
async def cb_sqr(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.qr_photo)
    await safe_edit(cq, "Send your payment QR code photo:", KB([B("❌ Cancel", "adm:pay", style="danger")]))


@router.message(StateFilter(AdmState.qr_photo), F.photo)
async def msg_sqr(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    db.set_setting("qr_file_id", msg.photo[-1].file_id)
    await state.clear()
    await msg.answer("✅ Custom QR saved!", reply_markup=KB([B("💳 UPI Settings", "adm:pay")]))


@router.callback_query(F.data == "adm:cqr")
async def cb_cqr(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    db.set_setting("qr_file_id", "")
    await cq.answer("Custom QR cleared.")
    await cb_adm_pay(cq, state)


@router.callback_query(F.data == "adm:banner")
async def cb_adm_banner(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.banner_photo)
    await safe_edit(cq, "Send a welcome banner photo (or clear it):", KB([B("🗑 Clear Banner", "adm:cbanner", style="danger")], [B("❌ Cancel", "adm:home")]))


@router.callback_query(F.data == "adm:cbanner")
async def cb_cbanner(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    db.set_setting("banner_file_id", "")
    await state.clear()
    await cq.answer("Banner cleared.")
    await render_admin_home(cq)


@router.message(StateFilter(AdmState.banner_photo), F.photo)
async def msg_banner(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    db.set_setting("banner_file_id", msg.photo[-1].file_id)
    await state.clear()
    await msg.answer("✅ Welcome banner updated!", reply_markup=KB([B("⚙️ Admin Home", "adm:home")]))


@router.callback_query(F.data == "adm:sup")
async def cb_adm_sup(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.support_url)
    await safe_edit(cq, f"Current support: <code>{esc(db.get_setting('support_link', ''))}</code>\n\nSend new link (<code>https://t.me/...</code>):", KB([B("❌ Cancel", "adm:home", style="danger")]))


@router.message(StateFilter(AdmState.support_url), F.text, ~F.text.startswith("/"))
async def msg_adm_sup(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    url = msg.text.strip()
    if not url.startswith(("https://", "@")):
        return await msg.answer("❌ Send https://t.me/... or @username")
    db.set_setting("support_link", url)
    await state.clear()
    await msg.answer("✅ Support link updated!", reply_markup=KB([B("⚙️ Admin Home", "adm:home")]))


@router.callback_query(F.data == "adm:fjoin")
async def cb_adm_fjoin(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    chs = db.get_setting("force_channels", []) or []
    lines = [f"• <b>{esc(c.get('title'))}</b> (<code>{c.get('chat_id')}</code>)" for c in chs]
    rows = [[B(f"🗑 {c.get('title', 'Ch')[:20]}", f"adm:fjdel:{idx}", style="danger")] for idx, c in enumerate(chs)]
    rows.append([B("➕ Add Channel", "adm:fjadd", style="success")])
    rows.append([B("⬅️ Admin Home", "adm:home")])
    await safe_edit(cq, f"🔐 <b>Force Join Channels</b>\n{SEP}\n" + ("\n".join(lines) or "<i>None configured.</i>"), KB(*rows))


@router.callback_query(F.data == "adm:fjadd")
async def cb_fjadd(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.add_fjoin)
    await safe_edit(cq, "Forward a post from the channel or send <code>@username</code> (Bot must be Admin there):", KB([B("❌ Cancel", "adm:fjoin", style="danger")]))


@router.message(StateFilter(AdmState.add_fjoin))
async def msg_fjadd(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    ref = msg.forward_from_chat.id if msg.forward_from_chat else (msg.text.strip() if msg.text else None)
    if not ref:
        return await msg.answer("❌ Forward a post or send @username.")
    try:
        chat = await msg.bot.get_chat(ref)
    except Exception as e:
        return await msg.answer(f"❌ Error: <code>{esc(e)}</code>", parse_mode="HTML")
    url = f"https://t.me/{chat.username}" if chat.username else ""
    chs = db.get_setting("force_channels", []) or []
    chs.append({"chat_id": chat.id, "title": chat.title or "Channel", "url": url})
    db.set_setting("force_channels", chs)
    await state.clear()
    await msg.answer(f"✅ Added <b>{esc(chat.title)}</b>!", parse_mode="HTML", reply_markup=KB([B("🔐 Force Join", "adm:fjoin")]))


@router.callback_query(F.data.startswith("adm:fjdel:"))
async def cb_fjdel(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    idx = int(cq.data.split(":", 2)[2])
    chs = db.get_setting("force_channels", []) or []
    if 0 <= idx < len(chs):
        chs.pop(idx)
        db.set_setting("force_channels", chs)
    await cq.answer("Removed.")
    await cb_adm_fjoin(cq, None)


@router.callback_query(F.data == "adm:bc")
async def cb_bc(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.broadcast)
    await safe_edit(cq, f"📢 <b>Broadcast</b>\n{SEP}\nSend the text or photo message to broadcast to all users:", KB([B("❌ Cancel", "adm:home", style="danger")]))


@router.message(StateFilter(AdmState.broadcast))
async def msg_bc(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    await state.clear()
    uids = db.get_all_user_ids()
    sent, fail = 0, 0
    status = await msg.answer(f"📤 Sending to {len(uids)} users...")
    for uid in uids:
        try:
            await msg.copy_to(uid)
            sent += 1
        except Exception:
            fail += 1
        await asyncio.sleep(0.04)
    await status.edit_text(f"✅ Broadcast complete!\n• Sent: <b>{sent}</b>\n• Failed: <b>{fail}</b>", parse_mode="HTML")


# ==================== Reseller Program Admin Controls ====================

@router.callback_query(F.data == "adm:res")
async def cb_adm_res(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    enabled = bool(db.get_setting("reseller_enabled", True))
    fee = float(db.get_setting("reseller_fee", 200.0) or 0.0)
    tut = str(db.get_setting("reseller_tutorial_url", "") or "")
    all_r = db.list_resellers()
    lines = []
    for r in all_r[:8]:
        dot = "🟢" if child_manager.is_running(r["owner_id"]) else "🔴"
        uname = f"@{esc(r['bot_username'])}" if r.get("bot_username") else "no token"
        lines.append(f"• {dot} <code>{r['owner_id']}</code> — {uname} (+{float(r.get('profit_pct') or 0):g}%)")
    text = (
        f"💼 <b>RESELLER PROGRAM SETTINGS</b>\n{SEP}\n"
        f"• <b>Status:</b> {'🟢 ENABLED' if enabled else '🔴 PAUSED'}\n"
        f"• <b>One-Time Fee:</b> <b>{fmt_inr(fee)}</b>\n"
        f"• <b>Tutorial URL:</b> <code>{esc(tut or 'Not set')}</code>\n"
        f"• <b>Total Resellers:</b> {len(all_r)} (Live: {child_manager.running_count()})\n\n"
        + ("\n".join(lines) if lines else "<i>No reseller bots activated yet.</i>")
    )
    kb = KB(
        [B(f"Toggle: {'ON' if enabled else 'OFF'}", "adm:res_tog", style="success" if enabled else "danger"), B("💰 Change Fee", "adm:res_fee", style="primary")],
        [B("▶️ Set Tutorial URL", "adm:res_tut", style="primary"), B("🔄 Refresh", "adm:res")],
        [B("⬅️ Admin Home", "adm:home")],
    )
    await safe_edit(cq, text, kb)


@router.callback_query(F.data == "adm:res_tog")
async def cb_adm_res_tog(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    cur = bool(db.get_setting("reseller_enabled", True))
    db.set_setting("reseller_enabled", not cur)
    await cq.answer(f"Reseller Program {'ON' if not cur else 'OFF'}")
    await cb_adm_res(cq, None)


@router.callback_query(F.data == "adm:res_fee")
async def cb_adm_res_fee(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.reseller_fee)
    await safe_edit(cq, "Send new One-Time Reseller Activation Fee in ₹ (example: <code>200</code>):", KB([B("❌ Cancel", "adm:res", style="danger")]))


@router.message(StateFilter(AdmState.reseller_fee), F.text, ~F.text.startswith("/"))
async def msg_adm_res_fee(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    try:
        v = round(float(msg.text.replace("₹", "").strip()), 2)
        assert v >= 0
    except Exception:
        return await msg.answer("❌ Send a valid positive number.")
    db.set_setting("reseller_fee", v)
    await state.clear()
    await msg.answer(f"✅ Reseller fee updated to <b>{fmt_inr(v)}</b>!", parse_mode="HTML", reply_markup=KB([B("💼 Reseller Settings", "adm:res")]))


@router.callback_query(F.data == "adm:res_tut")
async def cb_adm_res_tut(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await cq.answer()
    await state.set_state(AdmState.reseller_tut)
    await safe_edit(cq, "Send tutorial video/post URL (<code>https://...</code>) or send <code>clear</code> to remove:", KB([B("❌ Cancel", "adm:res", style="danger")]))


@router.message(StateFilter(AdmState.reseller_tut), F.text, ~F.text.startswith("/"))
async def msg_adm_res_tut(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    raw = msg.text.strip()
    if raw.lower() == "clear":
        db.set_setting("reseller_tutorial_url", "")
        await state.clear()
        return await msg.answer("✅ Tutorial link cleared.", reply_markup=KB([B("💼 Reseller Settings", "adm:res")]))
    if not raw.startswith("https://"):
        return await msg.answer("❌ URL must start with https://")
    db.set_setting("reseller_tutorial_url", raw)
    await state.clear()
    await msg.answer("✅ Tutorial URL saved!", reply_markup=KB([B("💼 Reseller Settings", "adm:res")]))


# ==================== Support Tickets Inbox ====================

@router.callback_query(F.data == "adm:tkts")
async def cb_adm_tkts(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    tkts = db.list_open_tickets(limit=20)
    if not tkts:
        return await safe_edit(
            cq,
            f"🎫 <b>SUPPORT TICKETS INBOX</b>\n{SEP}\n<i>All clear — no open tickets.</i>",
            KB([B("⬅️ Admin Home", "adm:home")]),
        )
    lines = []
    rows = []
    for t in tkts:
        ic = "🟢" if t["status"] == "open" else "💬"
        lines.append(f"{ic} <b>#{t['id']}</b> · <code>{t['user_id']}</code> · [{esc(t['category'])}] — <i>{esc(t['subject'][:32])}</i>")
        rows.append([B(f"{ic} #{t['id']} · {t['user_id']} · {t['category'][:12]}", f"adm:tkt_view:{t['id']}", style="primary")])
    rows.append([B("⬅️ Admin Home", "adm:home")])
    await safe_edit(
        cq,
        f"🎫 <b>SUPPORT TICKETS ({len(tkts)})</b>\n{SEP}\n" + "\n".join(lines),
        KB(*rows),
    )


@router.callback_query(F.data.startswith("adm:tkt_view:"))
async def cb_adm_tkt_view(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    tid = int(cq.data.split(":", 2)[2])
    t = db.get_ticket(tid)
    if not t:
        return await cq.answer("Ticket not found.", show_alert=True)
    try:
        await cq.answer()
    except Exception:
        pass
    u = db.get_user(t["user_id"]) or {}
    msgs = db.list_ticket_messages(tid, limit=12)
    conv = []
    for m in msgs:
        who = "👑 Support" if m["sender_role"] == "admin" else f"👤 {esc(u.get('name') or 'User')}"
        conv.append(f"<b>{who}:</b> {esc(m['message'][:300])}")
    text = (
        f"🎫 <b>TICKET #{t['id']} — {esc(t['category'])}</b>\n{SEP}\n"
        f"• <b>User:</b> {esc(u.get('name') or 'User')} (<code>{t['user_id']}</code>)\n"
        f"• <b>Status:</b> <b>{str(t['status']).upper()}</b> | <b>Updated:</b> {fmt_dt(t['updated_at'])}\n\n"
        f"<blockquote>" + "\n\n".join(conv) + "</blockquote>"
    )
    rows = []
    if t["status"] != "closed":
        rows.append([
            B("💬 Reply", f"adm:tkt_reply:{tid}", style="success"),
            B("🔒 Close", f"adm:tkt_close:{tid}", style="danger"),
        ])
    rows.append([B("⬅️ Tickets Inbox", "adm:tkts"), B("⚙️ Admin Home", "adm:home")])
    await safe_edit(cq, text, KB(*rows))


@router.callback_query(F.data.startswith("adm:tkt_reply:"))
async def cb_adm_tkt_reply(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    tid = int(cq.data.split(":", 2)[2])
    t = db.get_ticket(tid)
    if not t:
        return await cq.answer("Ticket not found.", show_alert=True)
    await state.set_state(AdmState.tkt_reply)
    await state.update_data(adm_reply_tid=tid)
    await cq.answer()
    await safe_edit(
        cq,
        f"💬 <b>Admin Reply — Ticket #{tid}</b>\n{SEP}\nSend your reply text (or photo with caption) to send to user <code>{t['user_id']}</code>:",
        KB([B("❌ Cancel", f"adm:tkt_view:{tid}", style="danger")]),
    )


@router.message(StateFilter(AdmState.tkt_reply))
async def msg_adm_tkt_reply(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    data = await state.get_data()
    tid = int(data.get("adm_reply_tid") or 0)
    await state.clear()
    text_body = (msg.text or msg.caption or "").strip()
    photo_fid = msg.photo[-1].file_id if msg.photo else ""
    if not tid or (not text_body and not photo_fid):
        return await msg.answer("Reply cancelled.")
    t = db.add_ticket_message(tid, "admin", msg.from_user.id, text_body or "[Screenshot]", photo_fid)
    if not t:
        return await msg.answer("Ticket not found.")
    try:
        if photo_fid:
            await msg.bot.send_photo(
                t["user_id"],
                photo_fid,
                caption=f"💬 <b>Support Reply — Ticket #{tid}</b>\n{SEP}\n{esc(text_body)}",
                parse_mode="HTML",
                reply_markup=KB([B(f"👁 View / Reply #{tid}", f"tkt:view:{tid}", style="primary")]),
            )
        else:
            await msg.bot.send_message(
                t["user_id"],
                f"💬 <b>Support Reply — Ticket #{tid}</b>\n{SEP}\n{esc(text_body)}",
                parse_mode="HTML",
                reply_markup=KB([B(f"👁 View / Reply #{tid}", f"tkt:view:{tid}", style="primary")]),
            )
    except Exception:
        pass
    await msg.answer(
        f"✅ Reply delivered to Ticket <b>#{tid}</b>!",
        parse_mode="HTML",
        reply_markup=KB([B(f"👁 View Ticket #{tid}", f"adm:tkt_view:{tid}", style="primary"), B("🎫 Inbox", "adm:tkts")]),
    )


@router.callback_query(F.data.startswith("adm:tkt_close:"))
async def cb_adm_tkt_close(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    tid = int(cq.data.split(":", 2)[2])
    t = db.get_ticket(tid)
    if not t:
        return await cq.answer("Ticket not found.", show_alert=True)
    db.close_ticket(tid)
    await cq.answer(f"🔒 Ticket #{tid} closed!", show_alert=True)
    try:
        await cq.bot.send_message(
            t["user_id"],
            f"🔒 Your support ticket <b>#{tid}</b> has been marked as resolved & closed.",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await cb_adm_tkts(cq, None)


# ==================== VIP Manager ====================

@router.callback_query(F.data == "adm:vip")
async def cb_adm_vip(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    plans = db.get_vip_plans()
    lines = [
        f"• {esc(p['badge'])} — <b>{fmt_inr(p['price'])}</b> / {p.get('days', 30)}d (<b>{float(p.get('discount_pct', 0)):g}% OFF</b>)"
        for key, p in plans.items()
    ]
    rows = [
        [B("🥈 Assign Silver", "adm:vip_pick:silver", style="primary"), B("🥇 Assign Gold", "adm:vip_pick:gold", style="primary")],
        [B("💎 Assign Diamond", "adm:vip_pick:diamond", style="success"), B("🚫 Revoke VIP", "adm:vip_pick:none", style="danger")],
        [B("⬅️ Admin Home", "adm:home")],
    ]
    await safe_edit(
        cq,
        f"👑 <b>VIP MANAGER</b>\n{SEP}\n" + "\n".join(lines) + "\n\n<i>Tap an action to grant, extend, or revoke VIP for any user ID:</i>",
        KB(*rows),
    )


@router.callback_query(F.data.startswith("adm:vip_pick:"))
async def cb_adm_vip_pick(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    tier = cq.data.split(":", 2)[2].lower()
    if tier not in ("silver", "gold", "diamond", "none"):
        return await cq.answer("Invalid tier.", show_alert=True)
    await state.set_state(AdmState.vip_user)
    await state.update_data(vip_tier=tier)
    await cq.answer()
    prompt = (
        "Send <code>USER_ID</code> to revoke VIP (example: <code>123456789</code>):"
        if tier == "none"
        else f"Send <code>USER_ID DAYS</code> to assign <b>{vip_badge(tier)}</b> (example: <code>123456789 30</code>):"
    )
    await safe_edit(
        cq,
        f"👑 <b>VIP UPDATE — {esc(tier.upper())}</b>\n{SEP}\n{prompt}",
        KB([B("❌ Cancel", "adm:vip", style="danger")]),
    )


@router.message(StateFilter(AdmState.vip_user), F.text, ~F.text.startswith("/"))
async def msg_adm_vip_user(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    data = await state.get_data()
    tier = str(data.get("vip_tier") or "none").lower()
    parts = msg.text.strip().split()
    try:
        uid = int(parts[0])
        days = 0 if tier == "none" else (int(parts[1]) if len(parts) >= 2 else 30)
        assert uid > 0
    except Exception:
        return await msg.answer("❌ Format: <code>USER_ID DAYS</code> (e.g. <code>123456789 30</code>)", parse_mode="HTML")
    if not db.get_user(uid):
        return await msg.answer(f"❌ User <code>{uid}</code> not found in database.", parse_mode="HTML")
    await state.clear()
    exp = db.set_user_vip(uid, "none" if days <= 0 else tier, days=days)
    if tier == "none" or days <= 0:
        await msg.answer(f"✅ Revoked VIP from <code>{uid}</code>.", parse_mode="HTML", reply_markup=KB([B("👑 VIP Manager", "adm:vip")]))
    else:
        await msg.answer(
            f"✅ Assigned <b>{vip_badge(tier)}</b> to <code>{uid}</code> until <b>{fmt_dt(exp)}</b>.",
            parse_mode="HTML",
            reply_markup=KB([B("👑 VIP Manager", "adm:vip")]),
        )
        try:
            await msg.bot.send_message(
                uid,
                f"🎉 <b>VIP UPGRADED!</b>\n{SEP}\n"
                f"• <b>Tier:</b> <b>{vip_badge(tier)}</b>\n"
                f"• <b>Valid Until:</b> {fmt_dt(exp)}\n"
                f"<i>Your automatic VIP checkout discount is now active!</i>",
                parse_mode="HTML",
                reply_markup=KB([B("👑 VIP Club", "vip:home", style="success")]),
            )
        except Exception:
            pass


# ==================== Promo Codes Manager ====================

@router.callback_query(F.data == "adm:promos")
async def cb_adm_promos(cq: CallbackQuery, state: FSMContext | None = None) -> None:
    if not _is_adm(cq):
        return
    if state is not None:
        await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    codes = db.list_promo_codes(limit=20)
    lines = []
    rows = [[B("➕ Create Promo Code", "adm:promo_new", style="success")]]
    for p in codes:
        lines.append(f"• <code>{esc(p['code'])}</code> — <b>{fmt_inr(p['amount'])}</b> ({p['used_count']}/{p['max_uses']} used)")
        rows.append([B(f"🗑 {p['code']} ({fmt_inr(p['amount'])} · {p['used_count']}/{p['max_uses']})", f"adm:promo_del:{p['code']}", style="danger")])
    rows.append([B("⬅️ Admin Home", "adm:home")])
    await safe_edit(
        cq,
        f"🎁 <b>PROMO CODES ({len(codes)})</b>\n{SEP}\n"
        + ("\n".join(lines) if lines else "<i>No promo codes created yet.</i>")
        + "\n\n<i>Tap any code to delete it:</i>",
        KB(*rows),
    )


@router.callback_query(F.data == "adm:promo_new")
async def cb_adm_promo_new(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return
    await state.set_state(AdmState.promo_create)
    await cq.answer()
    await safe_edit(
        cq,
        f"➕ <b>CREATE PROMO CODE</b>\n{SEP}\n"
        "Send in 1 line: <code>CODE AMOUNT MAX_USES</code>\n"
        "Example: <code>VIP50 50 10</code>",
        KB([B("❌ Cancel", "adm:promos", style="danger")]),
    )


@router.message(StateFilter(AdmState.promo_create), F.text, ~F.text.startswith("/"))
async def msg_adm_promo_new(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    parts = msg.text.strip().split()
    if len(parts) < 2:
        return await msg.answer("❌ Use format: <code>CODE AMOUNT MAX_USES</code> (e.g. <code>VIP50 50 10</code>)", parse_mode="HTML")
    code = parts[0]
    try:
        amt = float(parts[1].replace("₹", ""))
        uses = int(parts[2]) if len(parts) >= 3 else 1
    except Exception:
        return await msg.answer("❌ Invalid amount or max uses.")
    ok, res = db.create_promo_code(code, amt, uses, created_by=msg.from_user.id)
    if not ok:
        return await msg.answer(f"❌ {esc(res)}", parse_mode="HTML")
    await state.clear()
    await msg.answer(
        f"✅ Promo code <code>{esc(res)}</code> created!\n• Credit: <b>{fmt_inr(amt)}</b>\n• Max Uses: <b>{uses}</b>",
        parse_mode="HTML",
        reply_markup=KB([B("🎁 Promo Codes", "adm:promos", style="primary")]),
    )


@router.callback_query(F.data.startswith("adm:promo_del:"))
async def cb_adm_promo_del(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return
    code = cq.data.split(":", 2)[2]
    ok = db.delete_promo_code(code)
    await cq.answer(f"Deleted {code}" if ok else "Not found.")
    await cb_adm_promos(cq, None)
