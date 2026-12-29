"""Integrated TgStore Reciever / Seller Desk (safe listings, live rates, withdrawals & admin review).

Zero OTP, 2FA password, private phone number, or .session file collection.
Uses the shared Store wallet (users.balance) atomically via receiver_db.
"""
import re
from typing import Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

import db
import receiver_db
from utils import B, KB, SEP, chunk, esc, fmt_dt, fmt_inr, normalize_support, safe_edit

router = Router()
cancel_router = Router()

_SMALLCAPS_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
)


def sc(text: str) -> str:
    """Convert ASCII letters to crisp Unicode Small Caps for premium inline buttons."""
    return str(text or "").translate(_SMALLCAPS_MAP)


def parse_amount(raw: str) -> Optional[float]:
    s = str(raw or "").strip().replace(",", "").lstrip("₹$€")
    if not re.fullmatch(r"\d+(?:\.\d{1,2})?", s):
        return None
    val = float(s)
    return round(val, 2) if val > 0 else None


def safe_tme_url(raw: str) -> str:
    s = normalize_support(raw)
    if s and re.fullmatch(r"https://t\.me/[A-Za-z0-9_+\-/=?&]+", s):
        return s
    return ""


class SellState(StatesGroup):
    label = State()
    details = State()
    proof = State()


class WithdrawState(StatesGroup):
    destination = State()
    amount = State()


class RcvAdminState(StatesGroup):
    add_rate = State()
    min_wd = State()
    reject_reason = State()
    payout_utr = State()


def _is_adm(ev) -> bool:
    u = getattr(ev, "from_user", None)
    return bool(u and db.is_admin(u.id))


# ==================== Rates (/rates) ====================

def _rates_view():
    rates = receiver_db.list_rates(active_only=True)
    min_wd = receiver_db.get_min_withdraw()
    lines = []
    for r in rates:
        note = f" · <i>{esc(r['note'])}</i>" if r["note"] else ""
        lines.append(
            f"{r['flag']} <b>{esc(r['country'])}</b> ({esc(r['tier'])}) — <b>{fmt_inr(r['rate'])}</b>{note}"
        )
    body = "\n".join(lines) if lines else "<i>No active rates right now. Check back soon!</i>"
    text = (
        f"💵 <b>{sc('LIVE RATE LIST')}</b>\n{SEP}\n"
        f"{body}\n{SEP}\n"
        f"💸 <b>Min Withdraw:</b> <b>{fmt_inr(min_wd)}</b>\n"
        f"<i>Rates update live from the Receiver Admin Desk.</i>"
    )
    kb = KB(
        [B(f"📥 {sc('SELL AN ACCOUNT')}", "rcv:sell", style="success")],
        [
            B(f"📋 {sc('MY LISTINGS')}", "rcv:listings", style="primary"),
            B(f"💸 {sc('WITHDRAW')}", "rcv:claim", style="success"),
        ],
        [B(f"⬅️ {sc('MAIN MENU')}", "home:main", style="primary")],
    )
    return text, kb


@router.message(Command("rates"))
async def cmd_rates(msg: Message, state: FSMContext) -> None:
    await state.clear()
    text, kb = _rates_view()
    await msg.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "rcv:rates")
async def cb_rates(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.answer()
    text, kb = _rates_view()
    await safe_edit(cq, text, kb)


# ==================== How It Works (/how) ====================

def _how_view():
    min_wd = fmt_inr(receiver_db.get_min_withdraw())
    sup_url = safe_tme_url(str(db.get_setting("support_link", "") or ""))
    sup_line = f"\n💬 <b>Support:</b> {esc(sup_url)}" if sup_url else ""
    text = (
        f"❓ <b>{sc('HOW IT WORKS')}</b>\n{SEP}\n"
        f"1️⃣ <b>Check Rate List</b> (<code>/rates</code>)\n"
        f"Har country &amp; tier ka live payout rate dekho.\n\n"
        f"2️⃣ <b>Submit Listing</b> (<code>/sell</code>)\n"
        f"Country choose karo, public handle/label, short details aur optional screenshot bhejo.\n\n"
        f"3️⃣ <b>Admin Verification</b>\n"
        f"Review pass hote hi payout seedha aapke <b>Shared Wallet</b> me credit ho jata hai.\n\n"
        f"4️⃣ <b>Track Status</b> (<code>/listings</code>)\n"
        f"Apni pending / approved / rejected listings live dekho.\n\n"
        f"5️⃣ <b>Withdraw or Shop</b> (<code>/claim</code>)\n"
        f"Minimum <b>{min_wd}</b> se <b>UPI / Bank / USDT</b> withdraw karo — ya balance se Store me buy karo.\n{SEP}\n"
        f"<i>🔒 Safety Guarantee: Is desk me kabhi bhi Telegram OTP, 2FA password, private phone number, ya .session file nahi li jati.</i>"
        f"{sup_line}"
    )
    rows = [
        [
            B(f"📥 {sc('SELL ACCOUNT')}", "rcv:sell", style="success"),
            B(f"💵 {sc('RATE LIST')}", "rcv:rates", style="primary"),
        ]
    ]
    if sup_url:
        rows.append([B(f"💬 {sc('SUPPORT')}", url=sup_url, style="primary")])
    rows.append([B(f"⬅️ {sc('MAIN MENU')}", "home:main", style="primary")])
    return text, KB(*rows)


@router.message(Command("how"))
async def cmd_how(msg: Message, state: FSMContext) -> None:
    await state.clear()
    text, kb = _how_view()
    await msg.answer(text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)


@router.callback_query(F.data == "rcv:how")
async def cb_how(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.answer()
    text, kb = _how_view()
    await safe_edit(cq, text, kb)


# ==================== Cancel (/cancel) ====================

@cancel_router.message(Command("cancel"))
async def cmd_cancel(msg: Message, state: FSMContext) -> None:
    cur = await state.get_state()
    await state.clear()
    kb = KB(
        [
            B(f"📥 {sc('SELL ACCOUNT')}", "rcv:sell", style="success"),
            B(f"💵 {sc('RATE LIST')}", "rcv:rates", style="primary"),
        ],
        [B(f"🏠 {sc('MAIN MENU')}", "home:main", style="primary")],
    )
    if cur:
        await msg.answer(f"❌ <b>Current action cancelled.</b>\n{SEP}\nWapas menu par jao:", parse_mode="HTML", reply_markup=kb)
    else:
        await msg.answer("ℹ️ Koi active action nahi chal raha.", parse_mode="HTML", reply_markup=kb)


# ==================== Sell Listing Wizard (/sell) ====================

def _sell_countries_view():
    rates = receiver_db.list_rates(active_only=True)
    if not rates:
        return (
            f"📥 <b>{sc('SELL AN ACCOUNT')}</b>\n{SEP}\n<i>Abhi koi country active nahi hai. Thodi der baad try karo.</i>",
            KB([B(f"⬅️ {sc('MAIN MENU')}", "home:main", style="primary")]),
        )
    btns = [
        B(f"{r['flag']} {sc(r['code'])} · {fmt_inr(r['rate'])}", f"rcv:cty:{r['code']}", style="primary")
        for r in rates
    ]
    rows = chunk(btns, 2)
    rows.append([B(f"💵 {sc('FULL RATE LIST')}", "rcv:rates", style="success")])
    rows.append([B(f"⬅️ {sc('MAIN MENU')}", "home:main", style="danger")])
    text = (
        f"📥 <b>{sc('SELL AN ACCOUNT')}</b>  ·  <i>Step 1/4</i>\n{SEP}\n"
        f"Select the <b>country</b> for your listing:\n"
        f"<i>🔒 Safe desk: OTP, 2FA password, private number ya .session file mat bhejna.</i>"
    )
    return text, KB(*rows)


@router.message(Command("sell"))
async def cmd_sell(msg: Message, state: FSMContext) -> None:
    await state.clear()
    text, kb = _sell_countries_view()
    await msg.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "rcv:sell")
async def cb_sell_start(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.answer()
    text, kb = _sell_countries_view()
    await safe_edit(cq, text, kb)


@router.callback_query(F.data.startswith("rcv:cty:"))
async def cb_sell_country(cq: CallbackQuery, state: FSMContext) -> None:
    code = cq.data.split(":", 2)[2].upper()
    rate = receiver_db.get_rate_by_code(code)
    if not rate or not rate["active"]:
        return await cq.answer("Country unavailable right now.", show_alert=True)
    await state.set_state(SellState.label)
    await state.update_data(
        country_code=rate["code"],
        country_name=rate["country"],
        flag=rate["flag"],
        tier=rate["tier"],
        quoted_rate=float(rate["rate"]),
    )
    await cq.answer()
    text = (
        f"📥 <b>{sc('SELL AN ACCOUNT')}</b>  ·  <i>Step 2/4</i>\n{SEP}\n"
        f"• <b>Selected:</b> {rate['flag']} <b>{esc(rate['country'])}</b> ({esc(rate['tier'])})\n"
        f"• <b>Estimated Payout:</b> <b>{fmt_inr(rate['rate'])}</b>\n\n"
        f"Ab apna <b>public label / handle / listing title</b> likh kar bhejo\n"
        f"<i>(Example: Fresh 2024 Profile, @public_handle, etc.)</i>\n\n"
        f"Cancel karne ke liye <code>/cancel</code> bhejo."
    )
    await safe_edit(cq, text, KB([B(f"❌ {sc('CANCEL')}", "rcv:sell", style="danger")]))


@router.message(SellState.label, F.text, ~F.text.startswith("/"))
async def msg_sell_label(msg: Message, state: FSMContext) -> None:
    label = (msg.text or "").strip()
    if len(label) < 2 or len(label) > 60:
        return await msg.answer("⚠️ Please send a short title/label (2–60 characters).")
    await state.update_data(label=label)
    await state.set_state(SellState.details)
    await msg.answer(
        f"📥 <b>{sc('SELL AN ACCOUNT')}</b>  ·  <i>Step 3/4</i>\n{SEP}\n"
        f"Short <b>listing details</b> bhejo (account age, region notes, ya koi public info):\n"
        f"<i>⚠️ Warning: OTP, 2FA password, private phone number ya session string mat likhna.</i>",
        parse_mode="HTML",
        reply_markup=KB([B(f"❌ {sc('CANCEL')}", "rcv:sell", style="danger")]),
    )


@router.message(SellState.details, F.text, ~F.text.startswith("/"))
async def msg_sell_details(msg: Message, state: FSMContext) -> None:
    details = (msg.text or "").strip()
    if len(details) < 3 or len(details) > 300:
        return await msg.answer("⚠️ Please send 3–300 characters of listing details.")
    await state.update_data(details=details, proof_file_id="")
    await state.set_state(SellState.proof)
    await msg.answer(
        f"📥 <b>{sc('SELL AN ACCOUNT')}</b>  ·  <i>Step 4/4</i>\n{SEP}\n"
        f"Optional: ek <b>verification screenshot</b> bhejo (ya seedha skip karke submit karo).",
        parse_mode="HTML",
        reply_markup=KB(
            [B(f"✅ {sc('SKIP & SUBMIT')}", "rcv:submit", style="success")],
            [B(f"❌ {sc('CANCEL')}", "rcv:sell", style="danger")],
        ),
    )


async def _finalize_listing(bot, user, state: FSMContext, target: Message | CallbackQuery) -> None:
    data = await state.get_data()
    if not data.get("country_code") or not data.get("label"):
        await state.clear()
        return
    lst = receiver_db.create_listing(
        user_id=user.id,
        country_code=data["country_code"],
        country_name=data["country_name"],
        flag=data["flag"],
        tier=data["tier"],
        label=data["label"],
        details=data.get("details", ""),
        quoted_rate=float(data["quoted_rate"]),
        proof_file_id=data.get("proof_file_id", ""),
    )
    await state.clear()

    user_text = (
        f"✅ <b>{sc('LISTING SUBMITTED')}</b>\n{SEP}\n"
        f"• <b>Ref ID:</b> <code>{esc(lst['ref'])}</code>\n"
        f"• <b>Country:</b> {lst['flag']} {esc(lst['country_name'])} ({esc(lst['tier'])})\n"
        f"• <b>Label:</b> {esc(lst['label'])}\n"
        f"• <b>Quoted Payout:</b> <b>{fmt_inr(lst['quoted_rate'])}</b>\n"
        f"• <b>Status:</b> ⏳ Pending Review\n{SEP}\n"
        f"<i>Approve hote hi payout aapke Wallet me auto-credit ho jayega.</i>"
    )
    kb = KB(
        [
            B(f"📋 {sc('MY LISTINGS')}", "rcv:listings", style="primary"),
            B(f"📥 {sc('SELL ANOTHER')}", "rcv:sell", style="success"),
        ],
        [B(f"🏠 {sc('MAIN MENU')}", "home:main", style="primary")],
    )
    await safe_edit(target, user_text, kb)

    adm_text = (
        f"🔔 <b>{sc('NEW RECEIVER LISTING')}</b>\n{SEP}\n"
        f"• <b>Ref:</b> <code>{esc(lst['ref'])}</code>\n"
        f"• <b>Seller:</b> {esc(user.full_name)} (<code>{user.id}</code>)\n"
        f"• <b>Country:</b> {lst['flag']} {esc(lst['country_name'])} · <b>{fmt_inr(lst['quoted_rate'])}</b>\n"
        f"• <b>Label:</b> {esc(lst['label'])}\n"
        f"• <b>Details:</b> {esc(lst['details'])}"
    )
    adm_kb = KB(
        [
            B(f"✅ {sc('APPROVE & CREDIT')}", f"rcvadm:lapp:{lst['id']}", style="success"),
            B(f"❌ {sc('REJECT')}", f"rcvadm:lrej:{lst['id']}", style="danger"),
        ],
        [B(f"⚙️ {sc('RECEIVER ADMIN')}", "rcvadm:home", style="primary")],
    )
    for aid in db.get_all_admin_ids():
        try:
            if lst["proof_file_id"]:
                await bot.send_photo(aid, lst["proof_file_id"], caption=adm_text, parse_mode="HTML", reply_markup=adm_kb)
            else:
                await bot.send_message(aid, adm_text, parse_mode="HTML", reply_markup=adm_kb)
        except Exception:
            continue


@router.message(SellState.proof, F.photo)
async def msg_sell_proof(msg: Message, state: FSMContext) -> None:
    await state.update_data(proof_file_id=msg.photo[-1].file_id)
    await _finalize_listing(msg.bot, msg.from_user, state, msg)


@router.callback_query(SellState.proof, F.data == "rcv:submit")
async def cb_sell_submit(cq: CallbackQuery, state: FSMContext) -> None:
    await cq.answer("✅ Submitting...")
    await _finalize_listing(cq.bot, cq.from_user, state, cq)


# ==================== My Listings (/listings) ====================

def _escrow_bar(status: str) -> str:
    s = str(status or "").lower()
    if s == "pending":
        return "🟢 Submitted → ⚪ Review → ⚪ Approved → ⚪ Paid"
    if s == "reviewing":
        return "✅ Submitted → 🟡 Review → ⚪ Approved → ⚪ Paid"
    if s == "approved":
        return "✅ Submitted → ✅ Review → ✅ Approved → 🟢 Credited"
    if s == "rejected":
        return "✅ Submitted → ❌ Rejected"
    if s == "cancelled":
        return "🚫 Cancelled"
    return s.title()


def _listings_view(user_id: int):
    items = receiver_db.list_user_listings(user_id, limit=10)
    if not items:
        return (
            f"📋 <b>{sc('MY LISTINGS')}</b>\n{SEP}\n<i>Abhi tak koi listing submit nahi ki hai.</i>",
            KB(
                [B(f"📥 {sc('SELL AN ACCOUNT')}", "rcv:sell", style="success")],
                [B(f"⬅️ {sc('MAIN MENU')}", "home:main", style="primary")],
            ),
        )
    ic_map = {"pending": "⏳", "reviewing": "🔍", "approved": "✅", "rejected": "❌", "cancelled": "🚫"}
    lines = []
    rows = []
    for x in items:
        ic = ic_map.get(x["status"], "•")
        status_lbl = "Under Review" if x["status"] == "reviewing" else x["status"].title()
        note = f"\n   📝 <i>Note: {esc(x['admin_note'])}</i>" if x["admin_note"] else ""
        lines.append(
            f"{ic} <code>{esc(x['ref'])}</code> · {x['flag']} {esc(x['label'][:24])} · <b>{fmt_inr(x['quoted_rate'])}</b> (<i>{status_lbl}</i>)\n"
            f"   {_escrow_bar(x['status'])}{note}"
        )
        if x["status"] == "pending":
            rows.append([B(f"❌ {sc('CANCEL')} {x['ref']}", f"rcv:lcan:{x['id']}", style="danger")])
    rows.append(
        [
            B(f"📥 {sc('SELL MORE')}", "rcv:sell", style="success"),
            B(f"🔄 {sc('REFRESH')}", "rcv:listings", style="primary"),
        ]
    )
    rows.append([B(f"⬅️ {sc('MAIN MENU')}", "home:main", style="primary")])
    text = f"📋 <b>{sc('MY LISTINGS')}</b> ({len(items)})\n{SEP}\n" + "\n\n".join(lines)
    return text, KB(*rows)


@router.message(Command("listings"))
async def cmd_listings(msg: Message, state: FSMContext) -> None:
    await state.clear()
    text, kb = _listings_view(msg.from_user.id)
    await msg.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "rcv:listings")
async def cb_listings(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.answer()
    text, kb = _listings_view(cq.from_user.id)
    await safe_edit(cq, text, kb)


@router.callback_query(F.data.startswith("rcv:lcan:"))
async def cb_listing_cancel(cq: CallbackQuery) -> None:
    lid = int(cq.data.split(":", 2)[2])
    ok = receiver_db.cancel_user_listing(lid, cq.from_user.id)
    if not ok:
        return await cq.answer("Listing cannot be cancelled.", show_alert=True)
    await cq.answer("🚫 Listing cancelled.")
    text, kb = _listings_view(cq.from_user.id)
    await safe_edit(cq, text, kb)


# ==================== Withdraw Balance (/claim) ====================

def _claim_start_view(user_id: int):
    bal = db.get_balance(user_id)
    min_wd = receiver_db.get_min_withdraw()
    if bal < min_wd:
        text = (
            f"💸 <b>{sc('WITHDRAW BALANCE')}</b>\n{SEP}\n"
            f"• <b>Available Balance:</b> <b>{fmt_inr(bal)}</b>\n"
            f"• <b>Minimum Withdraw:</b> <b>{fmt_inr(min_wd)}</b>\n\n"
            f"<i>Withdraw karne ke liye minimum {fmt_inr(min_wd)} balance chahiye. Listing submit karke earn karo!</i>"
        )
        return text, KB(
            [B(f"📥 {sc('SELL ACCOUNT')}", "rcv:sell", style="success"), B(f"📜 {sc('PAYOUT HISTORY')}", "rcv:whist", style="primary")],
            [B(f"👛 {sc('MY WALLET')}", "home:wallet", style="primary"), B(f"⬅️ {sc('MENU')}", "home:main")],
        )
    text = (
        f"💸 <b>{sc('WITHDRAW BALANCE')}</b>  ·  <i>Step 1/3</i>\n{SEP}\n"
        f"• <b>Available Balance:</b> <b>{fmt_inr(bal)}</b>\n"
        f"• <b>Minimum Withdraw:</b> <b>{fmt_inr(min_wd)}</b>\n\n"
        f"Choose your payout method:"
    )
    kb = KB(
        [
            B(f"🇮🇳 {sc('UPI')}", "rcv:wmeth:UPI", style="success"),
            B(f"🏦 {sc('BANK')}", "rcv:wmeth:Bank", style="primary"),
        ],
        [B(f"₮ {sc('USDT (TRC20)')}", "rcv:wmeth:USDT", style="success")],
        [B(f"📜 {sc('PAYOUT HISTORY')}", "rcv:whist", style="primary"), B(f"❓ {sc('HOW IT WORKS')}", "rcv:how", style="primary")],
        [B(f"⬅️ {sc('CANCEL')}", "home:main", style="danger")],
    )
    return text, kb


def _whist_view(user_id: int):
    items = receiver_db.list_user_withdrawals(user_id, limit=10)
    if not items:
        return (
            f"📜 <b>{sc('PAYOUT HISTORY')}</b>\n{SEP}\n<i>Abhi tak koi withdrawal request nahi hai.</i>",
            KB(
                [B(f"💸 {sc('WITHDRAW')}", "rcv:claim", style="success")],
                [B(f"⬅️ {sc('MAIN MENU')}", "home:main", style="primary")],
            ),
        )
    ic_map = {"pending": "⏳", "paid": "✅", "rejected": "↩️"}
    lines = []
    for w in items:
        ic = ic_map.get(w["status"], "•")
        lbl = "Refunded" if w["status"] == "rejected" else w["status"].title()
        note = f"\n   🧾 <b>Ref/UTR:</b> <code>{esc(w['admin_note'])}</code>" if w["admin_note"] and w["admin_note"] not in ("Paid", "Refunded") else ""
        lines.append(
            f"{ic} <code>{esc(w['ref'])}</code> · <b>{fmt_inr(w['amount'])}</b> · {esc(w['method'])} — <i>{lbl}</i> ({fmt_dt(w['created_at'])}){note}"
        )
    return (
        f"📜 <b>{sc('PAYOUT HISTORY')}</b> ({len(items)})\n{SEP}\n" + "\n".join(lines),
        KB(
            [B(f"💸 {sc('WITHDRAW')}", "rcv:claim", style="success"), B(f"🔄 {sc('REFRESH')}", "rcv:whist", style="primary")],
            [B(f"⬅️ {sc('MAIN MENU')}", "home:main", style="primary")],
        ),
    )


@router.message(Command("claim"))
async def cmd_claim(msg: Message, state: FSMContext) -> None:
    await state.clear()
    text, kb = _claim_start_view(msg.from_user.id)
    await msg.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "rcv:claim")
async def cb_claim(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.answer()
    text, kb = _claim_start_view(cq.from_user.id)
    await safe_edit(cq, text, kb)


@router.callback_query(F.data == "rcv:whist")
async def cb_whist(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.answer()
    text, kb = _whist_view(cq.from_user.id)
    await safe_edit(cq, text, kb)


@router.callback_query(F.data.startswith("rcv:wmeth:"))
async def cb_claim_method(cq: CallbackQuery, state: FSMContext) -> None:
    method = cq.data.split(":", 2)[2]
    if method not in ("UPI", "Bank", "USDT"):
        return await cq.answer("Invalid method.", show_alert=True)
    await state.set_state(WithdrawState.destination)
    await state.update_data(method=method)
    await cq.answer()
    hint = {
        "UPI": "name@upi",
        "Bank": "Name | A/C Number | IFSC",
        "USDT": "TRC20 wallet address",
    }[method]
    await safe_edit(
        cq,
        f"💸 <b>{sc('WITHDRAW BALANCE')}</b>  ·  <i>Step 2/3</i>\n{SEP}\n"
        f"Selected: <b>{method}</b>\n"
        f"Send your payout destination (<i>{hint}</i>):\n\n"
        f"Cancel karne ke liye <code>/cancel</code> bhejo.",
        KB([B(f"❌ {sc('CANCEL')}", "rcv:claim", style="danger")]),
    )


@router.message(WithdrawState.destination, F.text, ~F.text.startswith("/"))
async def msg_claim_dest(msg: Message, state: FSMContext) -> None:
    dest = (msg.text or "").strip()
    if len(dest) < 4 or len(dest) > 120:
        return await msg.answer("⚠️ Please enter a valid destination (4–120 characters).")
    bal = db.get_balance(msg.from_user.id)
    min_wd = receiver_db.get_min_withdraw()
    await state.update_data(destination=dest)
    await state.set_state(WithdrawState.amount)
    await msg.answer(
        f"💸 <b>{sc('WITHDRAW BALANCE')}</b>  ·  <i>Step 3/3</i>\n{SEP}\n"
        f"• <b>Available:</b> <b>{fmt_inr(bal)}</b>\n"
        f"• <b>Minimum:</b> <b>{fmt_inr(min_wd)}</b>\n\n"
        f"Enter the amount to withdraw — ya niche <b>WITHDRAW ALL</b> dabao:",
        parse_mode="HTML",
        reply_markup=KB(
            [B(f"💯 {sc('WITHDRAW ALL')} ({fmt_inr(bal)})", "rcv:wall", style="success")],
            [B(f"❌ {sc('CANCEL')}", "rcv:claim", style="danger")],
        ),
    )


async def _submit_withdrawal(bot, user, state: FSMContext, target: Message | CallbackQuery, amount: float) -> None:
    data = await state.get_data()
    method = data.get("method", "UPI")
    dest = data.get("destination", "")
    ok, wd, err = receiver_db.create_withdrawal(user.id, method, dest, amount)
    if not ok or not wd:
        await safe_edit(
            target,
            f"⚠️ <b>Withdrawal Failed</b>\n{esc(err)}",
            KB([B(f"🔄 {sc('TRY AGAIN')}", "rcv:claim", style="primary")], [B(f"🏠 {sc('MENU')}", "home:main")]),
        )
        await state.clear()
        return
    await state.clear()
    new_bal = db.get_balance(user.id)
    await safe_edit(
        target,
        f"✅ <b>{sc('WITHDRAWAL REQUESTED')}</b>\n{SEP}\n"
        f"• <b>Ref ID:</b> <code>{esc(wd['ref'])}</code>\n"
        f"• <b>Method:</b> {esc(wd['method'])}\n"
        f"• <b>Destination:</b> <code>{esc(wd['destination'])}</code>\n"
        f"• <b>Amount:</b> <b>{fmt_inr(wd['amount'])}</b>\n"
        f"• <b>Remaining Wallet:</b> {fmt_inr(new_bal)}\n"
        f"• <b>Status:</b> ⏳ Pending Payout",
        KB(
            [B(f"👛 {sc('MY WALLET')}", "home:wallet", style="primary"), B(f"🏠 {sc('MENU')}", "home:main", style="success")]
        ),
    )

    adm_text = (
        f"💸 <b>{sc('NEW WITHDRAWAL REQUEST')}</b>\n{SEP}\n"
        f"• <b>Ref:</b> <code>{esc(wd['ref'])}</code>\n"
        f"• <b>User:</b> {esc(user.full_name)} (<code>{user.id}</code>)\n"
        f"• <b>Method:</b> {esc(wd['method'])}\n"
        f"• <b>Destination:</b> <code>{esc(wd['destination'])}</code>\n"
        f"• <b>Amount:</b> <b>{fmt_inr(wd['amount'])}</b>"
    )
    adm_kb = KB(
        [
            B(f"✅ {sc('MARK PAID')}", f"rcvadm:wpay:{wd['id']}", style="success"),
            B(f"❌ {sc('REJECT & REFUND')}", f"rcvadm:wrej:{wd['id']}", style="danger"),
        ],
        [B(f"⚙️ {sc('RECEIVER ADMIN')}", "rcvadm:home", style="primary")],
    )
    for aid in db.get_all_admin_ids():
        try:
            await bot.send_message(aid, adm_text, parse_mode="HTML", reply_markup=adm_kb)
        except Exception:
            continue


@router.message(WithdrawState.amount, F.text, ~F.text.startswith("/"))
async def msg_claim_amount(msg: Message, state: FSMContext) -> None:
    amt = parse_amount(msg.text or "")
    if amt is None:
        return await msg.answer("⚠️ Enter a valid numeric amount (e.g. 100).")
    await _submit_withdrawal(msg.bot, msg.from_user, state, msg, amt)


@router.callback_query(WithdrawState.amount, F.data == "rcv:wall")
async def cb_claim_all(cq: CallbackQuery, state: FSMContext) -> None:
    bal = db.get_balance(cq.from_user.id)
    await cq.answer("Submitting withdrawal...")
    await _submit_withdrawal(cq.bot, cq.from_user, state, cq, bal)


# ==================== Receiver Admin Panel (rcvadm:*) ====================

async def render_rcv_admin(target: CallbackQuery | Message) -> None:
    st = receiver_db.get_receiver_stats()
    min_wd = receiver_db.get_min_withdraw()
    text = (
        f"📥 <b>{sc('RECEIVER ADMIN DESK')}</b>\n{SEP}\n"
        f"• <b>Pending Listings:</b> <b>{st['pending_listings']}</b> (Approved: {st['approved_listings']})\n"
        f"• <b>Pending Withdrawals:</b> <b>{st['pending_withdrawals']}</b>\n"
        f"• <b>Total Paid Out:</b> <b>{fmt_inr(st['total_paid'])}</b>\n"
        f"• <b>Active Rates:</b> {st['active_rates']}  |  <b>Min Withdraw:</b> {fmt_inr(min_wd)}"
    )
    kb = KB(
        [
            B(f"📋 {sc('LISTINGS')} ({st['pending_listings']})", "rcvadm:lsts", style="success"),
            B(f"💸 {sc('PAYOUTS')} ({st['pending_withdrawals']})", "rcvadm:wds", style="success"),
        ],
        [
            B(f"💵 {sc('EDIT RATES')}", "rcvadm:rates", style="primary"),
            B(f"⚙️ {sc('MIN WITHDRAW')}", "rcvadm:minwd", style="primary"),
        ],
        [B(f"⬅️ {sc('ADMIN PANEL')}", "adm:home", style="danger")],
    )
    await safe_edit(target, text, kb)


@router.callback_query(F.data == "rcvadm:home")
async def cb_rcvadm_home(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    await state.clear()
    await cq.answer()
    await render_rcv_admin(cq)


@router.callback_query(F.data == "rcvadm:lsts")
async def cb_rcvadm_lsts(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    await cq.answer()
    items = receiver_db.list_pending_listings(limit=8)
    if not items:
        return await safe_edit(
            cq,
            f"📋 <b>{sc('PENDING LISTINGS')}</b>\n{SEP}\n<i>Queue clear — no pending listings!</i>",
            KB([B(f"⬅️ {sc('BACK')}", "rcvadm:home", style="primary")]),
        )
    lines = []
    rows = []
    for x in items:
        st_ic = "🔍" if x["status"] == "reviewing" else "⏳"
        lines.append(
            f"{st_ic} <code>{esc(x['ref'])}</code> · {x['flag']} {esc(x['label'][:22])} · <b>{fmt_inr(x['quoted_rate'])}</b> (UID: <code>{x['user_id']}</code>)"
        )
        btn_row = []
        if x["status"] == "pending":
            btn_row.append(B(f"🔍 Review", f"rcvadm:lrev:{x['id']}", style="primary"))
        btn_row.append(B(f"✅ {x['ref']}", f"rcvadm:lapp:{x['id']}", style="success"))
        btn_row.append(B(f"❌ {x['ref']}", f"rcvadm:lrej:{x['id']}", style="danger"))
        rows.append(btn_row)
    rows.append([B(f"⬅️ {sc('BACK')}", "rcvadm:home", style="primary")])
    await safe_edit(cq, f"📋 <b>{sc('LISTINGS QUEUE')}</b> ({len(items)})\n{SEP}\n" + "\n".join(lines), KB(*rows))


@router.callback_query(F.data.startswith("rcvadm:lrev:"))
async def cb_rcvadm_lrev(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    lid = int(cq.data.split(":", 2)[2])
    rev = receiver_db.mark_listing_reviewing(lid, cq.from_user.id)
    if not rev:
        return await cq.answer("Already reviewing or reviewed.", show_alert=True)
    await cq.answer("🔍 Marked Under Review!")
    try:
        await cq.bot.send_message(
            rev["user_id"],
            f"🔍 <b>Listing Under Review</b>\n{SEP}\n"
            f"• <b>Ref:</b> <code>{esc(rev['ref'])}</code>\n"
            f"• <b>Country:</b> {rev['flag']} {esc(rev['country_name'])}\n"
            f"{_escrow_bar('reviewing')}",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await cb_rcvadm_lsts(cq)


@router.callback_query(F.data.startswith("rcvadm:lapp:"))
async def cb_rcvadm_lapp(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    lid = int(cq.data.split(":", 2)[2])
    rev = receiver_db.review_listing(lid, approved=True, admin_id=cq.from_user.id, note="Verified & credited")
    if not rev:
        return await cq.answer("Already reviewed.", show_alert=True)
    await cq.answer(f"✅ Approved & credited {fmt_inr(rev['quoted_rate'])}!", show_alert=True)
    try:
        new_bal = db.get_balance(rev["user_id"])
        await cq.bot.send_message(
            rev["user_id"],
            f"✅ <b>Listing Approved!</b>\n{SEP}\n"
            f"• <b>Ref:</b> <code>{esc(rev['ref'])}</code>\n"
            f"• <b>Credited:</b> <b>{fmt_inr(rev['quoted_rate'])}</b>\n"
            f"• <b>New Wallet Balance:</b> <b>{fmt_inr(new_bal)}</b>\n"
            f"{_escrow_bar('approved')}",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await cb_rcvadm_lsts(cq)


async def _do_reject_listing(bot, admin_id: int, lid: int, reason: str, target: CallbackQuery | Message) -> None:
    clean_reason = (reason or "Did not meet desk guidelines").strip()[:120]
    rev = receiver_db.review_listing(lid, approved=False, admin_id=admin_id, note=clean_reason)
    if not rev:
        await safe_edit(target, "⚠️ Listing already reviewed.", KB([B(f"⬅️ {sc('BACK')}", "rcvadm:lsts", style="primary")]))
        return
    try:
        await bot.send_message(
            rev["user_id"],
            f"❌ <b>Listing Rejected</b>\n{SEP}\n"
            f"• <b>Ref:</b> <code>{esc(rev['ref'])}</code>\n"
            f"• <b>Country:</b> {rev['flag']} {esc(rev['country_name'])}\n"
            f"• <b>Reason:</b> <i>{esc(clean_reason)}</i>\n"
            f"{_escrow_bar('rejected')}",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await safe_edit(
        target,
        f"❌ Rejected <code>{esc(rev['ref'])}</code>\n📝 <b>Reason:</b> <i>{esc(clean_reason)}</i>",
        KB([B(f"📋 {sc('LISTINGS QUEUE')}", "rcvadm:lsts", style="primary")]),
    )


@router.callback_query(F.data.startswith("rcvadm:lrej:"))
async def cb_rcvadm_lrej(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    lid = int(cq.data.split(":", 2)[2])
    lst = receiver_db.get_listing(lid)
    if not lst or lst["status"] not in ("pending", "reviewing"):
        return await cq.answer("Already reviewed.", show_alert=True)
    await state.set_state(RcvAdminState.reject_reason)
    await state.update_data(reject_lid=lid)
    await cq.answer()
    kb = KB(
        [B("Incomplete details", f"rcvadm:lrejr:{lid}:0", style="danger")],
        [B("Mismatch / invalid proof", f"rcvadm:lrejr:{lid}:1", style="danger")],
        [B("Duplicate listing", f"rcvadm:lrejr:{lid}:2", style="danger")],
        [B(f"⬅️ {sc('CANCEL')}", "rcvadm:lsts", style="primary")],
    )
    await safe_edit(
        cq,
        f"❌ <b>{sc('REJECT')} {esc(lst['ref'])}</b>\n{SEP}\n"
        f"Select a quick rejection reason or type a custom note:",
        kb,
    )


_REJECT_PRESETS = ["Incomplete details", "Mismatch / invalid proof", "Duplicate listing"]


@router.callback_query(F.data.startswith("rcvadm:lrejr:"))
async def cb_rcvadm_lrej_preset(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    parts = cq.data.split(":")
    lid = int(parts[2])
    idx = int(parts[3])
    reason = _REJECT_PRESETS[idx] if 0 <= idx < len(_REJECT_PRESETS) else "Rejected by admin"
    await state.clear()
    await cq.answer("❌ Rejecting...")
    await _do_reject_listing(cq.bot, cq.from_user.id, lid, reason, cq)


@router.message(RcvAdminState.reject_reason, F.text, ~F.text.startswith("/"))
async def msg_rcvadm_reject_reason(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    data = await state.get_data()
    lid = int(data.get("reject_lid") or 0)
    await state.clear()
    await _do_reject_listing(msg.bot, msg.from_user.id, lid, msg.text or "", msg)


@router.callback_query(F.data == "rcvadm:wds")
async def cb_rcvadm_wds(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    await cq.answer()
    items = receiver_db.list_pending_withdrawals(limit=8)
    if not items:
        return await safe_edit(
            cq,
            f"💸 <b>{sc('PENDING PAYOUTS')}</b>\n{SEP}\n<i>Queue clear — no pending withdrawals!</i>",
            KB([B(f"⬅️ {sc('BACK')}", "rcvadm:home", style="primary")]),
        )
    lines = []
    rows = []
    for w in items:
        lines.append(
            f"• <code>{esc(w['ref'])}</code> · <b>{fmt_inr(w['amount'])}</b> · {esc(w['method'])}: <code>{esc(w['destination'])}</code> (UID: <code>{w['user_id']}</code>)"
        )
        rows.append(
            [
                B(f"✅ Paid {w['ref']}", f"rcvadm:wpay:{w['id']}", style="success"),
                B(f"❌ Refund {w['ref']}", f"rcvadm:wrej:{w['id']}", style="danger"),
            ]
        )
    rows.append([B(f"⬅️ {sc('BACK')}", "rcvadm:home", style="primary")])
    await safe_edit(cq, f"💸 <b>{sc('PENDING PAYOUTS')}</b> ({len(items)})\n{SEP}\n" + "\n".join(lines), KB(*rows))


async def _do_mark_paid(bot, admin_id: int, wid: int, utr_note: str, target: CallbackQuery | Message) -> None:
    clean_utr = (utr_note or "").strip()[:120]
    rev = receiver_db.review_withdrawal(wid, paid=True, admin_id=admin_id, note=clean_utr or "Paid")
    if not rev:
        await safe_edit(target, "⚠️ Withdrawal already reviewed.", KB([B(f"⬅️ {sc('BACK')}", "rcvadm:wds", style="primary")]))
        return
    utr_line = f"\n• <b>UTR / TxID:</b> <code>{esc(clean_utr)}</code>" if clean_utr else ""
    try:
        await bot.send_message(
            rev["user_id"],
            f"💸 <b>Withdrawal Paid!</b>\n{SEP}\n"
            f"• <b>Ref:</b> <code>{esc(rev['ref'])}</code>\n"
            f"• <b>Amount:</b> <b>{fmt_inr(rev['amount'])}</b>\n"
            f"• <b>Method:</b> {esc(rev['method'])} (<code>{esc(rev['destination'])}</code>){utr_line}",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await safe_edit(
        target,
        f"✅ Marked <code>{esc(rev['ref'])}</code> as <b>Paid</b>!{utr_line}",
        KB([B(f"💸 {sc('PAYOUT QUEUE')}", "rcvadm:wds", style="primary")]),
    )


@router.callback_query(F.data.startswith("rcvadm:wpay:"))
async def cb_rcvadm_wpay(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    wid = int(cq.data.split(":", 2)[2])
    wd = receiver_db.get_withdrawal(wid)
    if not wd or wd["status"] != "pending":
        return await cq.answer("Already reviewed.", show_alert=True)
    await state.set_state(RcvAdminState.payout_utr)
    await state.update_data(pay_wid=wid)
    await cq.answer()
    await safe_edit(
        cq,
        f"💸 <b>{sc('CONFIRM PAYOUT')} {esc(wd['ref'])}</b>\n{SEP}\n"
        f"Send the <b>UTR / TxID</b> confirmation reference (or tap Skip):",
        KB(
            [B(f"✅ {sc('SKIP & MARK PAID')}", f"rcvadm:wskip:{wid}", style="success")],
            [B(f"⬅️ {sc('CANCEL')}", "rcvadm:wds", style="danger")],
        ),
    )


@router.callback_query(F.data.startswith("rcvadm:wskip:"))
async def cb_rcvadm_wskip(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    wid = int(cq.data.split(":", 2)[2])
    await state.clear()
    await cq.answer("✅ Marking paid...")
    await _do_mark_paid(cq.bot, cq.from_user.id, wid, "", cq)


@router.message(RcvAdminState.payout_utr, F.text, ~F.text.startswith("/"))
async def msg_rcvadm_payout_utr(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    data = await state.get_data()
    wid = int(data.get("pay_wid") or 0)
    await state.clear()
    await _do_mark_paid(msg.bot, msg.from_user.id, wid, msg.text or "", msg)


@router.callback_query(F.data.startswith("rcvadm:wrej:"))
async def cb_rcvadm_wrej(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    wid = int(cq.data.split(":", 2)[2])
    rev = receiver_db.review_withdrawal(wid, paid=False, admin_id=cq.from_user.id, note="Refunded")
    if not rev:
        return await cq.answer("Already reviewed.", show_alert=True)
    await cq.answer("↩️ Rejected & refunded!", show_alert=True)
    try:
        new_bal = db.get_balance(rev["user_id"])
        await cq.bot.send_message(
            rev["user_id"],
            f"↩️ <b>Withdrawal Rejected &amp; Refunded</b>\n{SEP}\n"
            f"• <b>Ref:</b> <code>{esc(rev['ref'])}</code>\n"
            f"• <b>Refunded:</b> <b>{fmt_inr(rev['amount'])}</b>\n"
            f"• <b>Wallet Balance:</b> <b>{fmt_inr(new_bal)}</b>",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await cb_rcvadm_wds(cq)


@router.callback_query(F.data == "rcvadm:rates")
async def cb_rcvadm_rates(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    await cq.answer()
    rates = receiver_db.list_rates(active_only=False)
    btns = [
        B(
            f"{'🟢' if r['active'] else '🔴'} {r['flag']} {r['code']} {fmt_inr(r['rate'])}",
            f"rcvadm:rtog:{r['code']}",
            style="success" if r["active"] else "danger",
        )
        for r in rates
    ]
    rows = chunk(btns, 2)
    rows.append([B(f"➕ {sc('ADD / UPDATE RATE')}", "rcvadm:radd", style="primary")])
    rows.append([B(f"⬅️ {sc('BACK')}", "rcvadm:home", style="primary")])
    await safe_edit(
        cq,
        f"💵 <b>{sc('MANAGE RATES')}</b>\n{SEP}\nTap any country to toggle ON/OFF live:",
        KB(*rows),
    )


@router.callback_query(F.data.startswith("rcvadm:rtog:"))
async def cb_rcvadm_rtog(cq: CallbackQuery) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    code = cq.data.split(":", 2)[2]
    t = receiver_db.toggle_rate_active(code)
    if not t:
        return await cq.answer("Rate not found.", show_alert=True)
    await cq.answer(f"{code}: {'ON' if t['active'] else 'OFF'}")
    await cb_rcvadm_rates(cq)


@router.callback_query(F.data == "rcvadm:radd")
async def cb_rcvadm_radd(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    await state.set_state(RcvAdminState.add_rate)
    await cq.answer()
    await safe_edit(
        cq,
        f"➕ <b>{sc('ADD / UPDATE RATE')}</b>\n{SEP}\n"
        f"Send in this format:\n<code>CODE|FLAG|COUNTRY|RATE|TIER|NOTE</code>\n\n"
        f"Example:\n<code>FR|🇫🇷|France|58|Premium|Verified listing</code>",
        KB([B(f"❌ {sc('CANCEL')}", "rcvadm:rates", style="danger")]),
    )


@router.message(RcvAdminState.add_rate, F.text, ~F.text.startswith("/"))
async def msg_rcvadm_radd(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    parts = [p.strip() for p in (msg.text or "").split("|")]
    if len(parts) < 4:
        return await msg.answer("⚠️ Format: <code>CODE|FLAG|COUNTRY|RATE|TIER|NOTE</code>", parse_mode="HTML")
    amt = parse_amount(parts[3])
    if amt is None:
        return await msg.answer("⚠️ Rate must be a positive number.")
    tier = parts[4] if len(parts) > 4 and parts[4] else "Standard"
    note = parts[5] if len(parts) > 5 else ""
    r = receiver_db.upsert_rate(parts[0], parts[1], parts[2], amt, tier, note)
    await state.clear()
    await msg.answer(
        f"✅ Saved: {r['flag']} <b>{esc(r['country'])}</b> ({r['code']}) — <b>{fmt_inr(r['rate'])}</b>",
        parse_mode="HTML",
        reply_markup=KB([B(f"💵 {sc('RATES')}", "rcvadm:rates", style="primary")]),
    )


@router.callback_query(F.data == "rcvadm:minwd")
async def cb_rcvadm_minwd(cq: CallbackQuery, state: FSMContext) -> None:
    if not _is_adm(cq):
        return await cq.answer("Admins only.", show_alert=True)
    await state.set_state(RcvAdminState.min_wd)
    await cq.answer()
    await safe_edit(
        cq,
        f"⚙️ <b>{sc('MIN WITHDRAW AMOUNT')}</b>\n{SEP}\n"
        f"Current: <b>{fmt_inr(receiver_db.get_min_withdraw())}</b>\nSend new minimum amount:",
        KB([B(f"❌ {sc('CANCEL')}", "rcvadm:home", style="danger")]),
    )


@router.message(RcvAdminState.min_wd, F.text, ~F.text.startswith("/"))
async def msg_rcvadm_minwd(msg: Message, state: FSMContext) -> None:
    if not _is_adm(msg):
        return
    amt = parse_amount(msg.text or "")
    if amt is None:
        return await msg.answer("⚠️ Send a valid positive amount.")
    db.set_setting("rcv_min_withdraw", amt)
    await state.clear()
    await msg.answer(
        f"✅ Min withdraw updated to <b>{fmt_inr(amt)}</b>",
        parse_mode="HTML",
        reply_markup=KB([B(f"⬅️ {sc('RECEIVER ADMIN')}", "rcvadm:home", style="primary")]),
    )
