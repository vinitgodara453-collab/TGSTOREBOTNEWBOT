"""Main Menu (/start), Wallet, My Orders, Live Sales, Language selector, and Force-Join verify."""
import math

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, KeyboardButton, Message, ReplyKeyboardMarkup

import db
from flags import flag_for
from i18n import tr
from utils import B, KB, SEP, check_force_join, esc, fmt_dt, fmt_inr, normalize_support, safe_edit

router = Router()

_BANNER_CACHE: dict[str, str] = {"file_id": ""}


def _lang(uid: int) -> str:
    return db.get_user_lang(uid)


async def build_home(user_id: int, full_name: str):
    lang = _lang(user_id)
    bal = db.get_balance(user_id)
    sup_url = normalize_support(db.get_setting("support_link", ""))

    # Exact layout matching Screenshot 1 (Account Store TG) with TG_X_STOREZBOT branding
    text = (
        f"🏠 <b>{tr(lang, 'welcome_title')}</b>\n"
        f"<b>{esc(full_name or 'User')}</b>\n\n"
        f"<i>{tr(lang, 'welcome_sub')}</i>\n\n"
        f"👛 <b>{tr(lang, 'wallet_bal')}: {fmt_inr(bal)}</b>\n\n"
        f"<i>{tr(lang, 'select_opt')}</i>"
    )
    rows = [
        [B(tr(lang, "btn_purchase"), "store:servers", style="primary")],
        [B(tr(lang, "btn_wallet"), "home:wallet", style="success"), B(tr(lang, "btn_deposit"), "dep:start", style="success")],
        [B(tr(lang, "btn_orders"), "home:orders:0", style="primary"), B(tr(lang, "btn_sales"), "home:sales", style="primary")],
        [B(tr(lang, "btn_reseller"), "res:home", style="success")],
    ]
    if sup_url:
        rows.append([B(tr(lang, "btn_support"), url=sup_url, style="danger")])
    rows.append([B(tr(lang, "btn_lang"), "home:lang")])
    if db.is_admin(user_id):
        rows.append([B(tr(lang, "btn_admin"), "adm:home", style="danger")])
    return text, KB(*rows)


def build_bottom_menu() -> ReplyKeyboardMarkup:
    """Persistent bottom reply keyboard matching TG_X_STOREZBOT buttons + Reseller Panel."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📲 Purchase Accounts"), KeyboardButton(text="👛 My Wallet")],
            [KeyboardButton(text="💳 Deposit"), KeyboardButton(text="💼 Reseller Panel")],
            [KeyboardButton(text="🛍 My Orders"), KeyboardButton(text="🛒 Sales")],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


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
async def cmd_start(msg: Message, state: FSMContext) -> None:
    await state.clear()
    await send_home(msg, msg.from_user.id, msg.from_user.full_name)
    try:
        await msg.answer("⌨️ Quick menu ready below:", reply_markup=build_bottom_menu())
    except Exception:
        pass


@router.message(F.text.in_({"📲 Purchase Accounts", "Purchase Accounts"}))
async def msg_quick_purchase(msg: Message, state: FSMContext) -> None:
    await state.clear()
    lang = _lang(msg.from_user.id)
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
    await msg.answer(text, reply_markup=KB(*rows), parse_mode="HTML")


@router.message(F.text.in_({"👛 My Wallet", "My Wallet"}))
async def msg_quick_wallet(msg: Message, state: FSMContext) -> None:
    await state.clear()
    u = db.get_user(msg.from_user.id) or {}
    lang = _lang(msg.from_user.id)
    text = (
        f"{tr(lang, 'wallet_title')}\n{SEP}\n"
        f"• <b>User ID:</b> <code>{msg.from_user.id}</code>\n"
        f"• <b>Available Balance:</b> <b>{fmt_inr(u.get('balance', 0))}</b>\n"
        f"• <b>Total Deposited:</b> {fmt_inr(u.get('total_deposited', 0))}\n"
        f"• <b>Total Spent:</b> {fmt_inr(u.get('total_spent', 0))}"
    )
    await msg.answer(
        text,
        reply_markup=KB([B("💳 Deposit Funds (UPI)", "dep:start", style="success")], [B(tr(lang, "btn_orders"), "home:orders:0", style="primary")]),
        parse_mode="HTML",
    )


@router.message(F.text.in_({"💳 Deposit", "Deposit"}))
async def msg_quick_deposit(msg: Message, state: FSMContext) -> None:
    await state.clear()
    text = (
        f"💳 <b>Deposit Money (UPI)</b>\n{SEP}\n"
        "<i>Choose a quick amount below or type any custom amount (₹10 – ₹50,000):</i>"
    )
    kb = KB(
        [B("₹50", "dep:amt:50", style="success"), B("₹100", "dep:amt:100", style="success"), B("₹200", "dep:amt:200", style="success")],
        [B("₹500", "dep:amt:500", style="primary"), B("₹1,000", "dep:amt:1000", style="primary"), B("₹2,000", "dep:amt:2000", style="primary")],
        [B("✏️ Custom Amount", "dep:custom", style="primary")],
        [B("↩️ Back", "home:main")],
    )
    await msg.answer(text, reply_markup=kb, parse_mode="HTML")


@router.message(F.text.in_({"🛍 My Orders", "My Orders"}))
async def msg_quick_orders(msg: Message, state: FSMContext) -> None:
    await state.clear()
    lang = _lang(msg.from_user.id)
    rows_db, total = db.list_user_orders(msg.from_user.id, page=0, per_page=6)
    if not rows_db:
        return await msg.answer(
            f"{tr(lang, 'orders_title')}\n{SEP}\n{tr(lang, 'no_orders')}",
            reply_markup=KB([B(tr(lang, "btn_purchase"), "store:servers", style="primary")]),
            parse_mode="HTML",
        )
    kb_rows = [
        [B(f"#{o['id']} · {flag_for(o['country_code'])} {o['title'][:18]} · {fmt_inr(o['price'])}", f"home:ord:{o['id']}", style="primary")]
        for o in rows_db
    ]
    kb_rows.append([B(tr(lang, "btn_back"), "home:main")])
    await msg.answer(f"{tr(lang, 'orders_title')} ({total})", reply_markup=KB(*kb_rows), parse_mode="HTML")


@router.message(F.text.in_({"🛒 Sales", "Sales"}))
async def msg_quick_sales(msg: Message, state: FSMContext) -> None:
    await state.clear()
    lang = _lang(msg.from_user.id)
    sm = db.get_sales_summary()
    bot_title = str(db.get_setting("bot_title", "TG_X_STOREZBOT"))
    text = (
        f"{tr(lang, 'sales_title')} — {esc(bot_title)}\n{SEP}\n"
        f"• <b>Total Delivered:</b> <b>{sm['total_orders']:,}</b> accounts\n"
        f"• <b>Server 1 Stock:</b> {sm['s1_stock']} available\n"
        f"• <b>Server 3 Stock:</b> {sm['s3_stock']} available"
    )
    await msg.answer(
        text,
        reply_markup=KB([B(tr(lang, "btn_purchase"), "store:servers", style="primary")], [B("🔄 Full Live Sales", "home:sales", style="success")]),
        parse_mode="HTML",
    )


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
    deps = db.list_user_deposits(cq.from_user.id, limit=4)
    dep_lines = []
    for d in deps:
        ic = "✅" if d["status"] == "approved" else ("❌" if d["status"] == "rejected" else "⏳")
        dep_lines.append(f"• {ic} {fmt_inr(d['amount'])} — <i>{d['status'].title()}</i> ({fmt_dt(d['created_at'])})")
    dep_block = "\n".join(dep_lines) if dep_lines else "<i>No recent deposits yet.</i>"
    text = (
        f"{tr(lang, 'wallet_title')}\n{SEP}\n"
        f"• <b>User ID:</b> <code>{cq.from_user.id}</code>\n"
        f"• <b>Available Balance:</b> <b>{fmt_inr(u.get('balance', 0))}</b>\n"
        f"• <b>Total Deposited:</b> {fmt_inr(u.get('total_deposited', 0))}\n"
        f"• <b>Total Spent:</b> {fmt_inr(u.get('total_spent', 0))}\n\n"
        f"<b>Recent Deposits:</b>\n{dep_block}"
    )
    kb = KB(
        [B("💳 Deposit Funds (UPI)", "dep:start", style="success")],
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
    srv_name = {"s1": "Server 1 [Main Server]", "s2": "Server 2 [Stable Acc]", "s3": "Server 3 [Budget Acc]"}.get(o["server"], o["server"])
    text = (
        f"🧾 <b>ORDER #{o['id']}</b>\n{SEP}\n"
        f"• <b>Server:</b> {srv_name}\n"
        f"• <b>Country:</b> {flag_for(o['country_code'])} {esc(o['country_name'])}\n"
        f"• <b>Price:</b> <b>{fmt_inr(o['price'])}</b>\n"
        f"• <b>Status:</b> {esc(o['status'].title())}\n"
        f"• <b>Date:</b> {fmt_dt(o['created_at'])}\n\n"
        f"<b>Account Details:</b>\n<pre>{esc(o['credentials'])}</pre>"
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
    top_lines = [
        f"  {i}. {flag_for(c['country_code'])} {esc(c['country_name'])} — <b>{c['cnt']} sold</b>"
        for i, c in enumerate(sm["top_countries"], start=1)
    ]
    rec_lines = [
        f"• #{r['id']} · {r['server'].upper()} · {flag_for(r['country_code'])} {esc(r['country_name'])} · <b>{fmt_inr(r['price'])}</b>"
        for r in sm["recent"]
    ]
    text = (
        f"{tr(lang, 'sales_title')} — {esc(bot_title)}\n{SEP}\n"
        f"• <b>Total Delivered:</b> <b>{sm['total_orders']:,}</b> accounts\n"
        f"• <b>Server 1 Stock:</b> {sm['s1_stock']} available\n"
        f"• <b>Server 3 Stock:</b> {sm['s3_stock']} available\n\n"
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
