"""Reseller Panel handler: TG_X_STOREZBOT branded child-bot builder, activation, and live management."""
from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

import child_manager
import db
from utils import B, KB, SEP, esc, fmt_inr, safe_edit

router = Router()


class ResState(StatesGroup):
    bot_token = State()
    profit_pct = State()
    upi_id = State()
    qr_photo = State()
    support_link = State()
    channels = State()


async def _del(msg: Message) -> None:
    try:
        await msg.delete()
    except Exception:
        pass


async def render_reseller_home(target: CallbackQuery | Message, uid: int) -> None:
    if not db.get_setting("reseller_enabled", True) and not db.is_admin(uid):
        return await safe_edit(
            target,
            f"💼 <b>Reseller Panel</b>\n{SEP}\n<i>Reseller program is temporarily paused. Check back soon!</i>",
            KB([B("↩️ Back", "home:main")]),
        )

    res = db.get_reseller(uid)
    bot_title = str(db.get_setting("bot_title", "TG_X_STOREZBOT"))
    fee = float(db.get_setting("reseller_fee", 200.0) or 0.0)
    tut_url = str(db.get_setting("reseller_tutorial_url", "") or "").strip()

    if not res:
        # Clean TG_X_STOREZBOT branded reseller pitch matching our button style
        text = (
            f"💼 <b>START YOUR OWN {esc(bot_title)} RESELLER BOT</b>\n{SEP}\n\n"
            "🚀 <b>Launch your own automated Telegram account store!</b>\n\n"
            "✨ <b>What You Get:</b>\n"
            "• 🤖 Your own branded Telegram bot live <b>24/7</b>\n"
            "• ⚡ 100% automated stock synced from our backend\n"
            "• 📈 Set your own custom profit margin (%)\n"
            "• 💳 Direct payments to your own <b>UPI ID &amp; QR</b>\n"
            "• 📢 Connect your own channels (Main / Sales / Proofs)\n"
            "• 🆘 Custom Support button pointing to your <code>@username</code>\n"
            "• 🛠 Full <code>/admin</code> dashboard inside your child bot\n"
            "• 🔒 Instant automated delivery &amp; wallet sync\n\n"
            f"💰 <b>One-Time Access Fee: {fmt_inr(fee)}</b>\n\n"
            "👇 <i>Activate below to connect your bot token instantly:</i>"
        )
        rows = [[B(f"🚀 Activate Panel ({fmt_inr(fee)})", "res:activate", style="success")]]
        row2 = [B("💳 Deposit Funds", "dep:start", style="primary")]
        if tut_url:
            row2.append(B("▶️ Tutorial", url=tut_url, style="primary"))
        rows.append(row2)
        rows.append([B("↩️ Back", "home:main")])
        return await safe_edit(target, text, KB(*rows))

    # Already activated reseller dashboard
    running = child_manager.is_running(uid)
    st = db.get_reseller_stats(uid)
    uname = f"@{esc(res['bot_username'])}" if res.get("bot_username") else "Not connected"
    status_txt = "🟢 Running 24/7" if running else ("🔴 Stopped" if res.get("bot_token") else "⚪ Waiting for token")

    text = (
        f"💼 <b>MY RESELLER PANEL</b>\n{SEP}\n"
        f"• <b>Child Bot:</b> {uname}\n"
        f"• <b>Status:</b> {status_txt}\n"
        f"• <b>Profit Margin:</b> <b>+{float(res.get('profit_pct') or 0):g}%</b>\n"
        f"• <b>UPI ID:</b> <code>{esc(res.get('upi_id') or 'NOT SET')}</code>\n"
        f"• <b>Support:</b> <code>{esc(res.get('support_link') or 'NOT SET')}</code>\n"
        f"• <b>Parent Wallet:</b> <b>{fmt_inr(db.get_balance(uid))}</b>\n\n"
        f"📊 <b>Stats:</b> {st['users']} users · {st['orders']} orders · Profit: <b>{fmt_inr(st['profit'])}</b>"
    )
    rows = []
    if not res.get("bot_token"):
        rows.append([B("🤖 Connect My Bot Token", "res:token", style="success")])
    else:
        toggle_btn = B("⏹ Stop Bot", "res:stop", style="danger") if running else B("▶️ Start Bot", "res:start", style="success")
        rows.append([toggle_btn, B("🔑 Change Token", "res:token", style="primary")])
    rows.extend(
        [
            [B("📈 Set Profit %", "res:profit", style="primary"), B("💳 Set UPI ID", "res:upi", style="primary")],
            [B("🖼 Set Custom QR", "res:qr", style="primary"), B("🆘 Support Link", "res:sup", style="primary")],
            [B("📢 Connect Channels", "res:ch", style="primary"), B("🔄 Refresh", "res:home", style="success")],
            [B("↩️ Back", "home:main")],
        ]
    )
    await safe_edit(target, text, KB(*rows))


@router.callback_query(F.data == "res:home")
async def cb_res_home(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    try:
        await cq.answer()
    except Exception:
        pass
    await render_reseller_home(cq, cq.from_user.id)


@router.message(F.text.in_({"💼 Reseller Panel", "Reseller Panel"}))
async def msg_res_home(msg: Message, state: FSMContext) -> None:
    await state.clear()
    await render_reseller_home(msg, msg.from_user.id)


@router.callback_query(F.data == "res:activate")
async def cb_res_activate(cq: CallbackQuery) -> None:
    if not db.get_setting("reseller_enabled", True) and not db.is_admin(cq.from_user.id):
        return await cq.answer("Reseller program is paused.", show_alert=True)
    fee = float(db.get_setting("reseller_fee", 200.0) or 0.0)
    res, status = db.activate_reseller_atomic(cq.from_user.id, fee)
    if status == "low_balance":
        return await cq.answer(f"❌ Insufficient balance! Need {fmt_inr(fee)}. Deposit first.", show_alert=True)
    if status == "already_active":
        await cq.answer("Already active!")
    else:
        await cq.answer("🎉 Reseller Panel Activated!", show_alert=True)
    await render_reseller_home(cq, cq.from_user.id)


@router.callback_query(F.data == "res:token")
async def cb_res_token(cq: CallbackQuery, state: FSMContext) -> None:
    if not db.get_reseller(cq.from_user.id):
        return await cq.answer("Activate Reseller Panel first.", show_alert=True)
    await cq.answer()
    await state.set_state(ResState.bot_token)
    await safe_edit(
        cq,
        f"🤖 <b>Connect Your Child Bot</b>\n{SEP}\n"
        "1. Open <b>@BotFather</b> and send <code>/newbot</code>\n"
        "2. Copy your Bot Token and paste it right here.\n\n"
        "<i>Your message will be deleted immediately for security.</i>",
        KB([B("❌ Cancel", "res:home", style="danger")]),
    )


@router.message(StateFilter(ResState.bot_token), F.text, ~F.text.startswith("/"))
async def msg_res_token(msg: Message, state: FSMContext) -> None:
    token = msg.text.strip()
    await _del(msg)
    await state.clear()
    if ":" not in token:
        return await msg.answer("❌ Invalid token format. Get it from @BotFather.", reply_markup=KB([B("💼 Reseller Panel", "res:home")]))
    wait = await msg.answer("⏳ Validating & launching your child bot...")
    ok, info = await child_manager.start_child_bot(msg.from_user.id, token)
    if not ok:
        return await wait.edit_text(f"❌ {esc(info)}", reply_markup=KB([B("💼 Reseller Panel", "res:home")]))
    await wait.edit_text(
        f"🎉 <b>YOUR RESELLER BOT IS LIVE!</b>\n{SEP}\n"
        f"• <b>Bot:</b> {esc(info)}\n"
        "• Open your bot and send <code>/start</code> or <code>/admin</code>.\n\n"
        "<i>Keep funds in your parent wallet so your child bot delivers orders automatically!</i>",
        parse_mode="HTML",
        reply_markup=KB([B("💼 Reseller Dashboard", "res:home", style="success")]),
    )


@router.callback_query(F.data == "res:start")
async def cb_res_start(cq: CallbackQuery) -> None:
    res = db.get_reseller(cq.from_user.id)
    if not res or not res.get("bot_token"):
        return await cq.answer("Connect a bot token first.", show_alert=True)
    ok, info = await child_manager.start_child_bot(cq.from_user.id, res["bot_token"])
    await cq.answer(f"🟢 Started {info}" if ok else f"❌ {info}", show_alert=True)
    await render_reseller_home(cq, cq.from_user.id)


@router.callback_query(F.data == "res:stop")
async def cb_res_stop(cq: CallbackQuery) -> None:
    await child_manager.stop_child_bot(cq.from_user.id, mark_inactive=True)
    await cq.answer("🔴 Child bot stopped.")
    await render_reseller_home(cq, cq.from_user.id)


@router.callback_query(F.data == "res:profit")
async def cb_res_profit(cq: CallbackQuery, state: FSMContext) -> None:
    await cq.answer()
    await state.set_state(ResState.profit_pct)
    await safe_edit(cq, "Send your custom profit margin % (example: <code>20</code>):", KB([B("❌ Cancel", "res:home", style="danger")]))


@router.message(StateFilter(ResState.profit_pct), F.text, ~F.text.startswith("/"))
async def msg_res_profit(msg: Message, state: FSMContext) -> None:
    try:
        v = round(float(msg.text.replace("%", "").strip()), 2)
        assert 0 <= v <= 500
    except Exception:
        return await msg.answer("❌ Send a number between 0 and 500.")
    db.update_reseller(msg.from_user.id, profit_pct=v)
    await state.clear()
    await msg.answer(f"✅ Profit margin set to <b>+{v:g}%</b>!", parse_mode="HTML", reply_markup=KB([B("💼 Reseller Panel", "res:home")]))


@router.callback_query(F.data == "res:upi")
async def cb_res_upi(cq: CallbackQuery, state: FSMContext) -> None:
    await cq.answer()
    await state.set_state(ResState.upi_id)
    await safe_edit(cq, "Send your own <b>UPI ID</b> (payments go directly to you):", KB([B("❌ Cancel", "res:home", style="danger")]))


@router.message(StateFilter(ResState.upi_id), F.text, ~F.text.startswith("/"))
async def msg_res_upi(msg: Message, state: FSMContext) -> None:
    upi = msg.text.strip()
    if "@" not in upi:
        return await msg.answer("❌ Invalid UPI ID format.")
    db.update_reseller(msg.from_user.id, upi_id=upi)
    await state.clear()
    await msg.answer(f"✅ UPI ID saved: <code>{esc(upi)}</code>", parse_mode="HTML", reply_markup=KB([B("💼 Reseller Panel", "res:home")]))


@router.callback_query(F.data == "res:qr")
async def cb_res_qr(cq: CallbackQuery, state: FSMContext) -> None:
    await cq.answer()
    await state.set_state(ResState.qr_photo)
    await safe_edit(cq, "Send your custom payment QR image:", KB([B("❌ Cancel", "res:home", style="danger")]))


@router.message(StateFilter(ResState.qr_photo), F.photo)
async def msg_res_qr(msg: Message, state: FSMContext) -> None:
    db.update_reseller(msg.from_user.id, qr_file_id=msg.photo[-1].file_id)
    await state.clear()
    await msg.answer("✅ Custom QR saved!", reply_markup=KB([B("💼 Reseller Panel", "res:home")]))


@router.callback_query(F.data == "res:sup")
async def cb_res_sup(cq: CallbackQuery, state: FSMContext) -> None:
    await cq.answer()
    await state.set_state(ResState.support_link)
    await safe_edit(cq, "Send your Support username/link (e.g. <code>@your_username</code>):", KB([B("❌ Cancel", "res:home", style="danger")]))


@router.message(StateFilter(ResState.support_link), F.text, ~F.text.startswith("/"))
async def msg_res_sup(msg: Message, state: FSMContext) -> None:
    db.update_reseller(msg.from_user.id, support_link=msg.text.strip())
    await state.clear()
    await msg.answer("✅ Support link saved!", reply_markup=KB([B("💼 Reseller Panel", "res:home")]))


@router.callback_query(F.data == "res:ch")
async def cb_res_ch(cq: CallbackQuery, state: FSMContext) -> None:
    await cq.answer()
    await state.set_state(ResState.channels)
    await safe_edit(
        cq,
        f"📢 <b>Connect Your 3 Channels</b>\n{SEP}\n"
        "Send in 1 line separated by <code>|</code>:\n"
        "<code>@main_channel | @sales_channel | @proof_channel</code>",
        KB([B("❌ Cancel", "res:home", style="danger")]),
    )


@router.message(StateFilter(ResState.channels), F.text, ~F.text.startswith("/"))
async def msg_res_ch(msg: Message, state: FSMContext) -> None:
    parts = [p.strip() for p in msg.text.split("|")]
    main_ch = parts[0] if len(parts) > 0 else ""
    sales_ch = parts[1] if len(parts) > 1 else ""
    proof_ch = parts[2] if len(parts) > 2 else ""
    db.update_reseller(msg.from_user.id, main_channel=main_ch, sales_channel=sales_ch, proof_channel=proof_ch)
    await state.clear()
    await msg.answer("✅ Channels saved!", reply_markup=KB([B("💼 Reseller Panel", "res:home")]))
