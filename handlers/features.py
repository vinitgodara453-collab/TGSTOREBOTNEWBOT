"""Quickcodes-style premium features: VIP Club, Leaderboard, Support Tickets, Promo Codes, and Refer & Earn."""
import urllib.parse
from typing import Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

import db
from utils import B, KB, SEP, esc, fmt_dt, fmt_inr, mask_name, safe_edit, vip_badge, vip_short

router = Router()

_BOT_USERNAME = ""


def set_bot_username(username: str) -> None:
    global _BOT_USERNAME
    _BOT_USERNAME = str(username or "").lstrip("@").strip()


class FeatureState(StatesGroup):
    promo_code = State()
    ticket_body = State()
    ticket_reply = State()


async def _notify_admins(bot, text: str, kb=None) -> None:
    for aid in db.get_all_admin_ids():
        try:
            await bot.send_message(aid, text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)
        except Exception:
            continue


# ==================== 👑 VIP Club ====================

async def render_vip_home(target: CallbackQuery | Message, uid: int) -> None:
    tier, exp, pct = db.get_user_vip(uid)
    bal = db.get_balance(uid)
    plans = db.get_vip_plans()
    exp_line = f"📅 <b>Valid Until:</b> {fmt_dt(exp)}" if exp else "<i>Unlock instant discounts on every order!</i>"
    disc_line = f"✨ <b>Active Discount:</b> <b>{pct:g}% OFF</b> on all accounts" if pct > 0 else "✨ <b>Active Discount:</b> 0%"

    plan_lines = []
    rows = []
    for key in ("silver", "gold", "diamond"):
        p = plans.get(key)
        if not p:
            continue
        plan_lines.append(
            f"{esc(p['badge'])} — <b>{fmt_inr(p['price'])}</b> <i>/ {p.get('days', 30)} Days</i>\n"
            f"   └ <i>{esc(p.get('perks', ''))}</i>"
        )
        mark = " ✓" if tier == key else ""
        style = "success" if key == "diamond" else "primary"
        rows.append([B(f"{p['badge']}{mark} · {fmt_inr(p['price'])}", f"vip:view:{key}", style=style)])

    rows.append([B("💳 Add Funds", "dep:start", style="success"), B("🏠 Main Menu", "home:main")])

    text = (
        f"👑 <b>VIP CLUB — PREMIUM MEMBERSHIP</b>\n{SEP}\n"
        f"<blockquote>"
        f"🎖 <b>Your Status:</b> {vip_badge(tier)}\n"
        f"{disc_line}\n"
        f"{exp_line}\n"
        f"👛 <b>Wallet:</b> <b>{fmt_inr(bal)}</b>"
        f"</blockquote>\n\n"
        + "\n\n".join(plan_lines)
        + "\n\n<i>Tap any tier below to activate or extend instantly:</i>"
    )
    await safe_edit(target, text, KB(*rows))


@router.message(Command("vip"))
async def cmd_vip(msg: Message, state: FSMContext) -> None:
    await state.clear()
    await render_vip_home(msg, msg.from_user.id)


@router.callback_query(F.data == "vip:home")
async def cb_vip_home(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    await render_vip_home(cq, cq.from_user.id)


@router.callback_query(F.data.startswith("vip:view:"))
async def cb_vip_view(cq: CallbackQuery) -> None:
    key = cq.data.split(":", 2)[2].lower()
    p = db.get_vip_plans().get(key)
    if not p:
        return await cq.answer("Tier not found.", show_alert=True)
    await cq.answer()
    bal = db.get_balance(cq.from_user.id)
    text = (
        f"{esc(p['badge'])}\n{SEP}\n"
        f"<blockquote>"
        f"💎 <b>Price:</b> <b>{fmt_inr(p['price'])}</b>\n"
        f"⏳ <b>Duration:</b> {int(p.get('days', 30))} Days\n"
        f"⚡️ <b>Auto Checkout Discount:</b> <b>{float(p.get('discount_pct', 0)):g}% OFF</b>\n"
        f"🎁 <b>Perks:</b> {esc(p.get('perks', ''))}"
        f"</blockquote>\n\n"
        f"👛 <b>Your Balance:</b> <b>{fmt_inr(bal)}</b>"
    )
    kb = KB(
        [B(f"✅ Activate {p['name']} — {fmt_inr(p['price'])}", f"vip:buy:{key}", style="success")],
        [B("💳 Deposit Funds", "dep:start", style="primary"), B("↩️ VIP Club", "vip:home")],
    )
    await safe_edit(cq, text, kb)


@router.callback_query(F.data.startswith("vip:buy:"))
async def cb_vip_buy(cq: CallbackQuery) -> None:
    key = cq.data.split(":", 2)[2].lower()
    ok, err, exp = db.purchase_vip_atomic(cq.from_user.id, key)
    if not ok:
        if err == "low_balance":
            return await cq.answer("❌ Insufficient wallet balance! Deposit first.", show_alert=True)
        return await cq.answer("❌ Could not activate VIP.", show_alert=True)
    p = db.get_vip_plans().get(key, {})
    await cq.answer(f"🎉 {p.get('name', 'VIP')} Activated!", show_alert=True)
    await safe_edit(
        cq,
        f"🎉 <b>VIP ACTIVATED!</b>\n{SEP}\n"
        f"<blockquote>"
        f"👑 <b>Tier:</b> {vip_badge(key)}\n"
        f"⚡️ <b>Discount:</b> <b>{float(p.get('discount_pct', 0)):g}% OFF</b> auto-applied on every order!\n"
        f"📅 <b>Valid Until:</b> {fmt_dt(exp)}\n"
        f"👛 <b>Remaining Balance:</b> <b>{fmt_inr(db.get_balance(cq.from_user.id))}</b>"
        f"</blockquote>",
        KB(
            [B("🛒 Buy Accounts (With Discount)", "store:servers", style="success")],
            [B("👑 VIP Club", "vip:home", style="primary"), B("🏠 Main Menu", "home:main")],
        ),
    )
    await _notify_admins(
        cq.bot,
        f"👑 <b>New VIP Upgrade</b>\n"
        f"• User: <code>{cq.from_user.id}</code> ({esc(cq.from_user.full_name)})\n"
        f"• Tier: {vip_badge(key)} ({fmt_inr(p.get('price', 0))})",
    )


# ==================== 🏆 Leaderboard (Top Users) ====================

async def render_leaderboard(target: CallbackQuery | Message, mode: str = "orders") -> None:
    lb = db.get_leaderboard(limit=10)
    medals = ["🥇", "🥈", "🥉"]
    is_ord = mode == "orders"
    items = lb["orders"] if is_ord else lb["deposits"]
    lines = []
    for i, r in enumerate(items, start=1):
        med = medals[i - 1] if i <= 3 else f"<code>{i:2d}.</code>"
        v_ic = vip_short(r.get("vip_tier", "none"))
        nm = esc(mask_name(r.get("name", ""), int(r.get("user_id", 0))))
        if is_ord:
            lines.append(f"{med} {v_ic} <b>{nm}</b> — <code>{r['ord_cnt']}</code> orders ({fmt_inr(r['total_spent'])})")
        else:
            lines.append(f"{med} {v_ic} <b>{nm}</b> — <b>{fmt_inr(r['total_deposited'])}</b>")

    body = "\n".join(lines) if lines else "<i>No rankings yet — be the first #1 champion!</i>"
    title = "🏆 <b>TOP USERS — BY ORDERS</b>" if is_ord else "💎 <b>TOP USERS — BY RECHARGES</b>"
    text = (
        f"{title}\n{SEP}\n"
        f"<blockquote>{body}</blockquote>\n\n"
        f"<i>Rankings update live in real time.</i>"
    )
    kb = KB(
        [
            B("📦 Orders" + (" ✓" if is_ord else ""), "lb:orders", style="primary"),
            B("💰 Recharges" + (" ✓" if not is_ord else ""), "lb:deps", style="success"),
        ],
        [B("👑 VIP Club", "vip:home", style="primary"), B("🏠 Main Menu", "home:main")],
    )
    await safe_edit(target, text, kb)


@router.message(Command("top"))
async def cmd_top(msg: Message) -> None:
    await render_leaderboard(msg, "orders")


@router.callback_query(F.data == "lb:orders")
async def cb_lb_orders(cq: CallbackQuery) -> None:
    await cq.answer()
    await render_leaderboard(cq, "orders")


@router.callback_query(F.data == "lb:deps")
async def cb_lb_deps(cq: CallbackQuery) -> None:
    await cq.answer()
    await render_leaderboard(cq, "deposits")


# ==================== 🎫 My Tickets (Support Desk) ====================

_TKT_CATS = [
    ("otp", "📩 OTP / Login"),
    ("deposit", "💳 Deposit / UPI"),
    ("account", "⚠️ Account Issue"),
    ("vip", "👑 VIP / Reseller"),
    ("other", "💬 Other"),
]


async def render_tickets_home(target: CallbackQuery | Message, uid: int) -> None:
    tkts = db.list_user_tickets(uid, limit=8)
    lines = []
    rows = [[B("➕ Open New Ticket", "tkt:new", style="success")]]
    if not tkts:
        lines.append("<i>You have no support tickets yet. Need help with an order, OTP or deposit? Open a ticket!</i>")
    else:
        for t in tkts:
            ic = "🟢" if t["status"] == "open" else ("💬" if t["status"] == "answered" else "⚫")
            lines.append(f"{ic} <b>#{t['id']}</b> [{esc(t['category'])}] — <i>{t['status'].title()}</i>")
            rows.append([B(f"{ic} #{t['id']} · {t['category'][:14]} · {t['status'].title()}", f"tkt:view:{t['id']}", style="primary")])
    rows.append([B("🏠 Main Menu", "home:main")])
    text = f"🎫 <b>MY SUPPORT TICKETS</b>\n{SEP}\n" + "\n".join(lines)
    await safe_edit(target, text, KB(*rows))


@router.message(Command("tickets"))
async def cmd_tickets(msg: Message, state: FSMContext) -> None:
    await state.clear()
    await render_tickets_home(msg, msg.from_user.id)


@router.callback_query(F.data == "tkt:home")
async def cb_tkt_home(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.answer()
    await render_tickets_home(cq, cq.from_user.id)


@router.callback_query(F.data == "tkt:new")
async def cb_tkt_new(cq: CallbackQuery) -> None:
    await cq.answer()
    rows = [[B(label, f"tkt:cat:{key}", style="primary")] for key, label in _TKT_CATS]
    rows.append([B("↩️ Back", "tkt:home")])
    await safe_edit(
        cq,
        f"🎫 <b>OPEN NEW TICKET</b>\n{SEP}\n<i>Select the issue category below:</i>",
        KB(*rows),
    )


@router.callback_query(F.data.startswith("tkt:cat:"))
async def cb_tkt_cat(cq: CallbackQuery, state: FSMContext) -> None:
    key = cq.data.split(":", 2)[2]
    cat_label = dict(_TKT_CATS).get(key, "General")
    await state.set_state(FeatureState.ticket_body)
    await state.update_data(tkt_cat=cat_label)
    await cq.answer()
    await safe_edit(
        cq,
        f"🎫 <b>New Ticket — {esc(cat_label)}</b>\n{SEP}\n"
        "Describe your issue clearly (include Order ID or UTR if applicable).\n"
        "<i>You can send text or a screenshot with caption:</i>",
        KB([B("❌ Cancel", "tkt:home", style="danger")]),
    )


@router.message(FeatureState.ticket_body)
async def msg_tkt_body(msg: Message, state: FSMContext) -> None:
    data = await state.get_data()
    cat = str(data.get("tkt_cat") or "General")
    text_body = (msg.text or msg.caption or "").strip()
    photo_fid = msg.photo[-1].file_id if msg.photo else ""
    if not text_body and not photo_fid:
        return await msg.answer("Please send a message or screenshot describing your issue.")
    await state.clear()
    t = db.create_ticket(msg.from_user.id, cat, text_body or "[Screenshot]", photo_fid)
    await msg.answer(
        f"✅ <b>Ticket #{t['id']} Created!</b>\n{SEP}\n"
        f"Category: <b>{esc(cat)}</b>\nOur team will reply directly here shortly.",
        parse_mode="HTML",
        reply_markup=KB(
            [B(f"👁 View Ticket #{t['id']}", f"tkt:view:{t['id']}", style="primary")],
            [B("🏠 Main Menu", "home:main")],
        ),
    )
    await _notify_admins(
        msg.bot,
        f"🎫 <b>New Support Ticket #{t['id']}</b>\n"
        f"• User: <code>{msg.from_user.id}</code> ({esc(msg.from_user.full_name)})\n"
        f"• Category: <b>{esc(cat)}</b>\n"
        f"• Message: {esc(text_body[:300])}",
        kb=KB([B(f"💬 Reply Ticket #{t['id']}", f"adm:tkt_view:{t['id']}", style="success")]),
    )


@router.callback_query(F.data.startswith("tkt:view:"))
async def cb_tkt_view(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    tid = int(cq.data.split(":", 2)[2])
    t = db.get_ticket(tid)
    if not t or (t["user_id"] != cq.from_user.id and not db.is_admin(cq.from_user.id)):
        return await cq.answer("Ticket not found.", show_alert=True)
    await cq.answer()
    msgs = db.list_ticket_messages(tid, limit=10)
    lines = []
    for m in msgs:
        who = "👑 Support" if m["sender_role"] == "admin" else "👤 You"
        lines.append(f"<b>{who}:</b> {esc(m['message'][:300])}")
    st_lbl = str(t["status"]).upper()
    text = (
        f"🎫 <b>TICKET #{t['id']} — {esc(t['category'])}</b>\n{SEP}\n"
        f"• <b>Status:</b> <b>{st_lbl}</b> | <b>Opened:</b> {fmt_dt(t['created_at'])}\n\n"
        f"<blockquote>" + "\n\n".join(lines) + "</blockquote>"
    )
    rows = []
    if t["status"] != "closed":
        rows.append([
            B("💬 Reply", f"tkt:reply:{tid}", style="success"),
            B("🔒 Close", f"tkt:close:{tid}", style="danger"),
        ])
    rows.append([B("↩️ My Tickets", "tkt:home")])
    await safe_edit(cq, text, KB(*rows))


@router.callback_query(F.data.startswith("tkt:reply:"))
async def cb_tkt_reply(cq: CallbackQuery, state: FSMContext) -> None:
    tid = int(cq.data.split(":", 2)[2])
    t = db.get_ticket(tid)
    if not t or t["user_id"] != cq.from_user.id:
        return await cq.answer("Ticket not found.", show_alert=True)
    await state.set_state(FeatureState.ticket_reply)
    await state.update_data(reply_tid=tid)
    await cq.answer()
    await safe_edit(
        cq,
        f"💬 <b>Reply to Ticket #{tid}</b>\n{SEP}\nSend your reply message (or screenshot):",
        KB([B("❌ Cancel", f"tkt:view:{tid}", style="danger")]),
    )


@router.message(FeatureState.ticket_reply)
async def msg_tkt_reply(msg: Message, state: FSMContext) -> None:
    data = await state.get_data()
    tid = int(data.get("reply_tid") or 0)
    await state.clear()
    text_body = (msg.text or msg.caption or "").strip()
    photo_fid = msg.photo[-1].file_id if msg.photo else ""
    if not tid or (not text_body and not photo_fid):
        return await msg.answer("Reply cancelled.")
    t = db.add_ticket_message(tid, "user", msg.from_user.id, text_body or "[Screenshot]", photo_fid)
    if not t:
        return await msg.answer("Ticket not found.")
    await msg.answer(
        f"✅ Reply sent to Ticket <b>#{tid}</b>!",
        parse_mode="HTML",
        reply_markup=KB([B(f"👁 View Ticket #{tid}", f"tkt:view:{tid}", style="primary")]),
    )
    await _notify_admins(
        msg.bot,
        f"💬 <b>User Reply on Ticket #{tid}</b>\n"
        f"• From: <code>{msg.from_user.id}</code>\n"
        f"• Message: {esc(text_body[:300])}",
        kb=KB([B(f"💬 Reply Ticket #{tid}", f"adm:tkt_view:{tid}", style="success")]),
    )


@router.callback_query(F.data.startswith("tkt:close:"))
async def cb_tkt_close(cq: CallbackQuery) -> None:
    tid = int(cq.data.split(":", 2)[2])
    t = db.get_ticket(tid)
    if not t or (t["user_id"] != cq.from_user.id and not db.is_admin(cq.from_user.id)):
        return await cq.answer("Ticket not found.", show_alert=True)
    db.close_ticket(tid)
    await cq.answer("🔒 Ticket closed!", show_alert=True)
    await render_tickets_home(cq, cq.from_user.id)


# ==================== 🎁 Promo Code Redemption ====================

@router.callback_query(F.data == "promo:home")
async def cb_promo_home(cq: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(FeatureState.promo_code)
    await cq.answer()
    await safe_edit(
        cq,
        f"🎁 <b>REDEEM PROMO CODE</b>\n{SEP}\n"
        "<i>Enter your promo / gift code below to claim instant wallet credit:</i>",
        KB([B("❌ Cancel", "home:main", style="danger")]),
    )


@router.message(FeatureState.promo_code)
async def msg_promo_code(msg: Message, state: FSMContext) -> None:
    code = (msg.text or "").strip()
    await state.clear()
    ok, info, amt = db.redeem_promo_atomic(msg.from_user.id, code)
    if not ok:
        return await msg.answer(
            info,
            parse_mode="HTML",
            reply_markup=KB([B("🔄 Try Again", "promo:home", style="primary"), B("🏠 Main Menu", "home:main")]),
        )
    new_bal = db.get_balance(msg.from_user.id)
    await msg.answer(
        f"{info}\n{SEP}\n"
        f"<blockquote>"
        f"💰 <b>Credited:</b> <b>+{fmt_inr(amt)}</b>\n"
        f"👛 <b>New Wallet Balance:</b> <b>{fmt_inr(new_bal)}</b>"
        f"</blockquote>",
        parse_mode="HTML",
        reply_markup=KB([B("🛒 Buy Accounts", "store:servers", style="success"), B("🏠 Main Menu", "home:main")]),
    )


# ==================== 🤝 Refer & Earn ====================

async def render_refer_home(target: CallbackQuery | Message, uid: int) -> None:
    st = db.get_referral_stats(uid)
    uname = _BOT_USERNAME or "TG_X_STOREZBOT"
    ref_link = f"https://t.me/{uname}?start=ref_{uid}"
    share_txt = urllib.parse.quote(f"👑 Verified Telegram Premium Accounts with Instant OTP! Join now: {ref_link}")
    text = (
        f"🤝 <b>REFER &amp; EARN — {st['bonus_pct']:g}% COMMISSION</b>\n{SEP}\n"
        f"<blockquote>"
        f"👥 <b>Total Invited:</b> <code>{st['invites']}</code> users\n"
        f"💰 <b>Total Earned:</b> <b>{fmt_inr(st['earned'])}</b>\n"
        f"⚡️ <b>Commission Rate:</b> <b>{st['bonus_pct']:g}%</b> on every approved deposit!"
        f"</blockquote>\n\n"
        f"<b>Your Personal Invite Link:</b>\n<code>{esc(ref_link)}</code>"
    )
    kb = KB(
        [B("📤 Share Invite Link", url=f"https://t.me/share/url?url={urllib.parse.quote(ref_link)}&text={share_txt}", style="success")],
        [B("👛 My Wallet", "home:wallet", style="primary"), B("🏠 Main Menu", "home:main")],
    )
    await safe_edit(target, text, kb)


@router.message(Command("refer"))
async def cmd_refer(msg: Message) -> None:
    await render_refer_home(msg, msg.from_user.id)


@router.callback_query(F.data == "ref:home")
async def cb_ref_home(cq: CallbackQuery) -> None:
    await cq.answer()
    await render_refer_home(cq, cq.from_user.id)
