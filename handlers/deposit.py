"""UPI Deposit flow with auto QR generation, custom QR option, UTR/screenshot proof, and instant admin alert."""
from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message

import db
from utils import B, KB, SEP, build_upi_url, esc, fmt_inr, generate_qr_png, safe_edit

router = Router()


class DepState(StatesGroup):
    amount = State()
    proof = State()


@router.callback_query(F.data == "dep:start")
async def cb_dep_start(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.answer()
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
    await safe_edit(cq, text, kb)


@router.callback_query(F.data == "dep:custom")
async def cb_dep_custom(cq: CallbackQuery, state: FSMContext) -> None:
    await cq.answer()
    await state.set_state(DepState.amount)
    await safe_edit(
        cq,
        f"💳 <b>Custom Deposit</b>\n{SEP}\nSend the amount in ₹ (example: <code>150</code>):",
        KB([B("❌ Cancel", "dep:start", style="danger")]),
    )


async def _show_qr(target: CallbackQuery | Message, state: FSMContext, amt: float) -> None:
    upi_id = str(db.get_setting("upi_id", "") or "").strip()
    if not upi_id:
        return await safe_edit(
            target,
            "❌ <b>UPI ID is not configured yet.</b> Please contact support.",
            KB([B("↩️ Back", "home:main")]),
        )
    payee = str(db.get_setting("upi_name", "TG_X_STOREZBOT") or "TG_X_STOREZBOT")
    qr_fid = str(db.get_setting("qr_file_id", "") or "")
    upi_url = build_upi_url(upi_id, payee, amt, f"DEP-{target.from_user.id}")

    await state.set_state(DepState.proof)
    await state.set_data({"amount": amt})

    caption = (
        f"💳 <b>Scan &amp; Pay {fmt_inr(amt)}</b>\n{SEP}\n"
        f"• <b>UPI ID:</b> <code>{esc(upi_id)}</code>\n"
        f"• <b>Amount:</b> <b>{fmt_inr(amt)}</b>\n\n"
        "After paying, send your <b>12-digit UTR number</b> or a <b>payment screenshot</b> right here for instant verification:"
    )
    kb = KB([B("❌ Cancel Deposit", "home:main", style="danger")])
    msg = target.message if isinstance(target, CallbackQuery) else target
    if qr_fid:
        try:
            await msg.answer_photo(qr_fid, caption=caption, reply_markup=kb, parse_mode="HTML")
            return
        except Exception:
            pass
    png = generate_qr_png(upi_url)
    if png:
        await msg.answer_photo(
            BufferedInputFile(png, filename="upi_qr.png"),
            caption=caption,
            reply_markup=kb,
            parse_mode="HTML",
        )
    else:
        await msg.answer(caption, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data.startswith("dep:amt:"))
async def cb_dep_amt(cq: CallbackQuery, state: FSMContext) -> None:
    amt = float(cq.data.split(":", 2)[2])
    await cq.answer()
    await _show_qr(cq, state, amt)


@router.message(StateFilter(DepState.amount), F.text, ~F.text.startswith("/"))
async def msg_dep_amount(msg: Message, state: FSMContext) -> None:
    try:
        amt = round(float(msg.text.replace("₹", "").replace(",", "").strip()), 2)
        if amt < 10 or amt > 50000:
            raise ValueError()
    except Exception:
        return await msg.answer("❌ Enter a valid amount between ₹10 and ₹50,000.")
    await _show_qr(msg, state, amt)


@router.message(StateFilter(DepState.proof), F.photo | (F.text & ~F.text.startswith("/")))
async def msg_dep_proof(msg: Message, state: FSMContext) -> None:
    data = await state.get_data()
    amt = float(data.get("amount") or 0)
    if amt <= 0:
        await state.clear()
        return await msg.answer("❌ Deposit session expired. Tap /start → Deposit again.")

    utr = ""
    ss_fid = ""
    if msg.photo:
        ss_fid = msg.photo[-1].file_id
        utr = (msg.caption or "").strip()[:40]
    else:
        utr = (msg.text or "").strip()[:40]
        if len(utr) < 6:
            return await msg.answer("❌ Send a valid UTR / reference number (or payment screenshot).")

    dep, status = db.create_deposit(msg.from_user.id, amt, utr=utr, screenshot_file_id=ss_fid)
    if status == "dup_utr":
        return await msg.answer("⚠️ This UTR number has already been submitted. Please send a fresh payment proof.")
    if not dep:
        return await msg.answer("❌ Could not record deposit. Please try again.")

    await state.clear()
    await msg.answer(
        f"✅ <b>Deposit Request Submitted (#{dep['id']})</b>\n{SEP}\n"
        f"• <b>Amount:</b> <b>{fmt_inr(amt)}</b>\n"
        f"• <b>UTR / Ref:</b> <code>{esc(utr or 'Screenshot')}</code>\n\n"
        "<i>Admin will verify &amp; credit your wallet shortly!</i>",
        parse_mode="HTML",
        reply_markup=KB([B("👛 My Wallet", "home:wallet", style="primary"), B("🏠 Main Menu", "home:main")]),
    )

    # Alert all admins with 1-tap Approve / Reject
    adm_text = (
        f"💳 <b>NEW DEPOSIT REQUEST #{dep['id']}</b>\n{SEP}\n"
        f"• <b>User:</b> {esc(msg.from_user.full_name)} (<code>{msg.from_user.id}</code>)\n"
        f"• <b>Amount:</b> <b>{fmt_inr(amt)}</b>\n"
        f"• <b>UTR / Ref:</b> <code>{esc(utr or 'Screenshot attached')}</code>"
    )
    adm_kb = KB(
        [
            B("✅ Approve & Credit", f"adm:dep_ok:{dep['id']}", style="success"),
            B("❌ Reject", f"adm:dep_no:{dep['id']}", style="danger"),
        ]
    )
    for aid in db.get_all_admin_ids():
        try:
            if ss_fid:
                await msg.bot.send_photo(aid, ss_fid, caption=adm_text, reply_markup=adm_kb, parse_mode="HTML")
            else:
                await msg.bot.send_message(aid, adm_text, reply_markup=adm_kb, parse_mode="HTML")
        except Exception:
            continue
