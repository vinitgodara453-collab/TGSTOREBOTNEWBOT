"""Live multi-bot runtime manager for Reseller child bots (hosted in the same process)."""
import asyncio
import logging
import math
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BufferedInputFile, CallbackQuery, Message

import db
import lzt
from flags import country_name_for, flag_for
from utils import B, KB, SEP, build_upi_url, chunk, esc, fmt_dt, fmt_inr, generate_qr_png, normalize_support, safe_edit

log = logging.getLogger("child_manager")

_RUNNING: dict[int, tuple[asyncio.Task, Bot]] = {}


class ChildDep(StatesGroup):
    amount = State()
    proof = State()


class ChildAdm(StatesGroup):
    profit = State()
    upi = State()
    qr = State()
    support = State()
    bc = State()


def is_running(reseller_id: int) -> bool:
    entry = _RUNNING.get(int(reseller_id))
    return bool(entry and not entry[0].done())


def running_count() -> int:
    return sum(1 for t, _ in _RUNNING.values() if not t.done())


def _markup_price(wholesale: float, profit_pct: float) -> float:
    return round(float(wholesale) * (1.0 + max(0.0, float(profit_pct)) / 100.0), 2)


def _build_child_router(reseller_id: int) -> Router:
    r = Router()

    def cfg() -> dict[str, Any]:
        return db.get_reseller(reseller_id) or {}

    def is_owner(uid: int) -> bool:
        return int(uid) == int(reseller_id)

    async def render_home(target: CallbackQuery | Message, uid: int, full_name: str) -> None:
        c = cfg()
        bal = db.get_r_balance(reseller_id, uid)
        sup_url = normalize_support(c.get("support_link") or "")
        text = (
            f"🏠 <b>Welcome back,</b>\n<b>{esc(full_name or 'User')}</b>\n\n"
            f"<i>{esc(c.get('bot_title') or 'Telegram Account Store')} — Instant delivery.</i>\n\n"
            f"👛 <b>Wallet Balance: {fmt_inr(bal)}</b>\n\n"
            "<i>Select an option below to get started:</i>"
        )
        rows = [
            [B("📲 Purchase Accounts", "cs:servers", style="primary")],
            [B("👛 My Wallet", "cs:wallet", style="success"), B("💳 Deposit", "cs:dep", style="success")],
            [B("🛍 My Orders", "cs:orders", style="primary")],
        ]
        if sup_url:
            rows.append([B("🆘 Support", url=sup_url, style="danger")])
        if is_owner(uid):
            rows.append([B("⚙️ Admin Panel", "ca:home", style="danger")])
        await safe_edit(target, text, KB(*rows))

    @r.message(CommandStart())
    async def c_start(msg: Message, state: FSMContext) -> None:
        await state.clear()
        db.upsert_r_user(reseller_id, msg.from_user.id, msg.from_user.full_name, msg.from_user.username or "")
        await render_home(msg, msg.from_user.id, msg.from_user.full_name)

    @r.callback_query(F.data == "cs:home")
    async def c_home(cq: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        try:
            await cq.answer()
        except Exception:
            pass
        db.upsert_r_user(reseller_id, cq.from_user.id, cq.from_user.full_name, cq.from_user.username or "")
        await render_home(cq, cq.from_user.id, cq.from_user.full_name)

    # ---------- Choose Server ----------
    @r.callback_query(F.data == "cs:servers")
    async def c_servers(cq: CallbackQuery) -> None:
        try:
            await cq.answer()
        except Exception:
            pass
        text = (
            "🖥 <b>Choose a Server</b>\n\n"
            "<b>Server 1 [Main Server]</b> — <i>Curated accounts, delivered instantly.</i>\n\n"
            "<b>Server 2 [Stable Acc]</b> — <i>Live marketplace stock.</i>\n\n"
            "<b>Server 3 [Budget Acc]</b> — <i>Value lineup sorted by price.</i>"
        )
        rows = []
        if db.get_setting("server1_enabled", True):
            rows.append([B("🖥 Server 1 [Main Server]", "cs:stk:s1:0", style="success")])
        if db.get_setting("server2_enabled", True) and lzt.is_configured():
            rows.append([B("🖥 Server 2 [Stable Acc]", "cs:s2:0", style="primary")])
        if db.get_setting("server3_enabled", True):
            rows.append([B("🖥 Server 3 [Budget Acc]", "cs:stk:s3:0", style="danger")])
        rows.append([B("↩️ Back", "cs:home")])
        await safe_edit(cq, text, KB(*rows))

    # ---------- S1 / S3 stock synced from parent store ----------
    @r.callback_query(F.data.startswith("cs:stk:"))
    async def c_stk_cty(cq: CallbackQuery) -> None:
        _, _, srv, page_s = cq.data.split(":")
        page = max(0, int(page_s))
        await cq.answer()
        ctys = db.list_stock_countries(srv)
        if not ctys:
            return await safe_edit(cq, f"<i>No stock available in {srv.upper()} right now.</i>", KB([B("↩️ Back", "cs:servers")]))
        pct = float(cfg().get("profit_pct") or 15.0)
        btns = [
            B(f"{flag_for(c['country_code'])} {c['country_name'][:12]} · {fmt_inr(_markup_price(c['min_price'], pct))}", f"cs:sl:{srv}:{c['country_code']}", style="primary")
            for c in ctys[page * 12 : (page + 1) * 12]
        ]
        rows = chunk(btns, 2)
        rows.append([B("↩️ Back", "cs:servers")])
        await safe_edit(cq, f"🖥 <b>{srv.upper()} Countries</b>\n{SEP}\n<i>Select a country:</i>", KB(*rows))

    @r.callback_query(F.data.startswith("cs:sl:"))
    async def c_stk_list(cq: CallbackQuery) -> None:
        _, _, srv, cc = cq.data.split(":")
        await cq.answer()
        items, _total = db.list_available_stock(srv, country_code=cc, page=0, per_page=8)
        if not items:
            return await safe_edit(cq, "<i>Sold out right now!</i>", KB([B("↩️ Back", f"cs:stk:{srv}:0")]))
        pct = float(cfg().get("profit_pct") or 15.0)
        rows = [
            [B(f"{flag_for(cc)} {it['title'][:18]} · {fmt_inr(_markup_price(it['price'], pct))}", f"cs:buy:{it['id']}", style="success")]
            for it in items
        ]
        rows.append([B("↩️ Back", f"cs:stk:{srv}:0")])
        await safe_edit(cq, f"{flag_for(cc)} <b>{esc(country_name_for(cc))}</b>\n{SEP}\n<i>Tap to buy instantly:</i>", KB(*rows))

    @r.callback_query(F.data.startswith("cs:buy:"))
    async def c_stk_buy(cq: CallbackQuery) -> None:
        sid = int(cq.data.split(":", 2)[2])
        it = db.get_stock_item(sid)
        if not it or it["status"] != "available":
            return await cq.answer("Sold out!", show_alert=True)
        pct = float(cfg().get("profit_pct") or 15.0)
        wholesale = round(float(it["price"]), 2)
        sell_price = _markup_price(wholesale, pct)

        if db.get_r_balance(reseller_id, cq.from_user.id) < sell_price:
            return await cq.answer("❌ Insufficient wallet balance! Please deposit first.", show_alert=True)
        if not db.charge_r_wallet(reseller_id, cq.from_user.id, sell_price):
            return await cq.answer("❌ Insufficient wallet balance!", show_alert=True)

        parent_ord, status = db.buy_stock_atomic(reseller_id, sid)
        if status != "ok" or not parent_ord:
            db.credit_r_wallet(reseller_id, cq.from_user.id, sell_price, refund=True)
            msg = "⚠️ Store owner balance low — please contact support." if status == "low_balance" else "❌ Account just sold out!"
            return await cq.answer(msg, show_alert=True)

        ro = db.create_r_order(
            reseller_id=reseller_id,
            user_id=cq.from_user.id,
            server=it["server"],
            item_ref=f"stock:{sid}",
            country_code=it["country_code"],
            country_name=it["country_name"],
            title=it["title"],
            wholesale_price=wholesale,
            sell_price=sell_price,
            credentials=parent_ord["credentials"],
            parent_order_id=parent_ord["id"],
        )
        await cq.answer("✅ Order Delivered!")
        await safe_edit(
            cq,
            f"🎉 <b>ORDER DELIVERED #{ro['id']}</b>\n{SEP}\n"
            f"• <b>Country:</b> {flag_for(ro['country_code'])} {esc(ro['country_name'])}\n"
            f"• <b>Paid:</b> <b>{fmt_inr(sell_price)}</b>\n\n"
            f"<b>Account Details:</b>\n<pre>{esc(ro['credentials'])}</pre>",
            KB([B("🛍 My Orders", "cs:orders", style="primary"), B("🏠 Main Menu", "cs:home")]),
        )

    # ---------- S2 Live Market ----------
    @r.callback_query(F.data.startswith("cs:s2:"))
    async def c_s2_cty(cq: CallbackQuery) -> None:
        page = max(0, int(cq.data.split(":", 2)[2]))
        await cq.answer()
        codes = await lzt.get_all_country_codes()
        per = 14
        pages = max(1, math.ceil(len(codes) / per))
        page = min(page, pages - 1)
        btns = [B(f"{flag_for(cc)} {country_name_for(cc)[:12]}", f"cs:s2l:{cc}", style="primary") for cc in codes[page * per : (page + 1) * per]]
        rows = chunk(btns, 2)
        nav = []
        if page > 0:
            nav.append(B("⬅️ Prev", f"cs:s2:{page - 1}"))
        nav.append(B(f"{page + 1}/{pages}", "cs:noop"))
        if page + 1 < pages:
            nav.append(B("Next ➡️", f"cs:s2:{page + 1}"))
        rows.append(nav)
        rows.append([B("↩️ Back", "cs:servers")])
        await safe_edit(cq, f"🖥 <b>Server 2 [Stable Acc]</b>\n{SEP}\n<i>Select a country:</i>", KB(*rows))

    @r.callback_query(F.data.startswith("cs:s2l:"))
    async def c_s2_list(cq: CallbackQuery) -> None:
        cc = cq.data.split(":", 2)[2]
        await cq.answer("⏳ Fetching live stock...")
        items, _total, _hn, err = await lzt.country_listings(cc, page=1, cat="all")
        if err or not items:
            return await safe_edit(cq, f"<i>{esc(err or 'No live listings found.')}</i>", KB([B("↩️ Back", "cs:s2:0")]))
        pct = float(cfg().get("profit_pct") or 15.0)
        lines = []
        for it in items[:6]:
            sp = _markup_price(it["my_price"], pct)
            lines.append(f"• {flag_for(cc)} {esc(it['title'][:22])} — <b>{fmt_inr(sp)}</b>")
        await safe_edit(
            cq,
            f"{flag_for(cc)} <b>{esc(country_name_for(cc))} — Server 2 Live</b>\n{SEP}\n"
            + "\n".join(lines)
            + "\n\n<i>Contact Support to reserve live Server 2 accounts.</i>",
            KB([B("↩️ Back", "cs:s2:0")]),
        )

    # ---------- Wallet / Orders / Deposit ----------
    @r.callback_query(F.data == "cs:wallet")
    async def c_wallet(cq: CallbackQuery) -> None:
        await cq.answer()
        bal = db.get_r_balance(reseller_id, cq.from_user.id)
        await safe_edit(
            cq,
            f"👛 <b>My Wallet</b>\n{SEP}\n• <b>User ID:</b> <code>{cq.from_user.id}</code>\n• <b>Balance:</b> <b>{fmt_inr(bal)}</b>",
            KB([B("💳 Deposit Funds", "cs:dep", style="success")], [B("↩️ Back", "cs:home")]),
        )

    @r.callback_query(F.data == "cs:orders")
    async def c_orders(cq: CallbackQuery) -> None:
        await cq.answer()
        ords = db.list_r_orders(reseller_id, cq.from_user.id, limit=6)
        if not ords:
            return await safe_edit(cq, f"🛍 <b>My Orders</b>\n{SEP}\n<i>No orders yet.</i>", KB([B("↩️ Back", "cs:home")]))
        blocks = [
            f"• <b>#{o['id']}</b> {flag_for(o['country_code'])} {esc(o['title'][:20])} — {fmt_inr(o['sell_price'])}\n<pre>{esc(o['credentials'][:120])}</pre>"
            for o in ords
        ]
        await safe_edit(cq, f"🛍 <b>My Orders</b>\n{SEP}\n" + "\n".join(blocks), KB([B("↩️ Back", "cs:home")]))

    @r.callback_query(F.data == "cs:dep")
    async def c_dep(cq: CallbackQuery, state: FSMContext) -> None:
        await cq.answer()
        await state.set_state(ChildDep.amount)
        await safe_edit(cq, f"💳 <b>Deposit (UPI)</b>\n{SEP}\nSend amount in ₹ (e.g. <code>100</code>):", KB([B("❌ Cancel", "cs:home", style="danger")]))

    @r.message(StateFilter(ChildDep.amount), F.text, ~F.text.startswith("/"))
    async def c_dep_amt(msg: Message, state: FSMContext) -> None:
        try:
            amt = round(float(msg.text.replace("₹", "").strip()), 2)
            assert 10 <= amt <= 50000
        except Exception:
            return await msg.answer("❌ Enter a valid amount between ₹10 and ₹50,000.")
        c = cfg()
        upi = str(c.get("upi_id") or "").strip()
        if not upi:
            await state.clear()
            return await msg.answer("❌ Reseller has not set their UPI ID yet. Contact Support.")
        await state.set_state(ChildDep.proof)
        await state.set_data({"amount": amt})
        cap = (
            f"💳 <b>Pay {fmt_inr(amt)}</b>\n{SEP}\n"
            f"• <b>UPI ID:</b> <code>{esc(upi)}</code>\n\n"
            "Send your <b>UTR number</b> or <b>payment screenshot</b> below:"
        )
        qr_fid = str(c.get("qr_file_id") or "")
        if qr_fid:
            try:
                await msg.answer_photo(qr_fid, caption=cap, parse_mode="HTML")
                return
            except Exception:
                pass
        png = generate_qr_png(build_upi_url(upi, c.get("bot_title") or "Store", amt))
        if png:
            await msg.answer_photo(BufferedInputFile(png, filename="qr.png"), caption=cap, parse_mode="HTML")
        else:
            await msg.answer(cap, parse_mode="HTML")

    @r.message(StateFilter(ChildDep.proof), F.photo | (F.text & ~F.text.startswith("/")))
    async def c_dep_proof(msg: Message, state: FSMContext) -> None:
        amt = float((await state.get_data()).get("amount") or 0)
        if amt <= 0:
            await state.clear()
            return await msg.answer("❌ Session expired.")
        utr = (msg.caption if msg.photo else msg.text or "").strip()[:40]
        ss_fid = msg.photo[-1].file_id if msg.photo else ""
        dep, st = db.create_r_deposit(reseller_id, msg.from_user.id, amt, utr=utr, screenshot_file_id=ss_fid)
        if st == "dup_utr":
            return await msg.answer("⚠️ Duplicate UTR. Send a fresh payment proof.")
        await state.clear()
        await msg.answer(f"✅ Deposit <b>#{dep['id']}</b> submitted! Owner will approve soon.", parse_mode="HTML")
        adm_kb = KB([B("✅ Approve", f"ca:ok:{dep['id']}", style="success"), B("❌ Reject", f"ca:no:{dep['id']}", style="danger")])
        try:
            await msg.bot.send_message(
                reseller_id,
                f"💳 <b>New Deposit #{dep['id']}</b>\nUser: <code>{msg.from_user.id}</code>\nAmount: <b>{fmt_inr(amt)}</b>\nUTR: <code>{esc(utr or 'Screenshot')}</code>",
                parse_mode="HTML",
                reply_markup=adm_kb,
            )
        except Exception:
            pass

    # ---------- Child Bot Admin Panel ----------
    async def render_ca_home(target: CallbackQuery | Message) -> None:
        st = db.get_reseller_stats(reseller_id)
        c = cfg()
        text = (
            f"🛠 <b>RESELLER ADMIN PANEL</b>\n{SEP}\n"
            f"• <b>Users:</b> {st['users']} | <b>Orders:</b> {st['orders']}\n"
            f"• <b>Revenue:</b> {fmt_inr(st['revenue'])} | <b>Est. Profit:</b> <b>{fmt_inr(st['profit'])}</b>\n"
            f"• <b>Pending Deposits:</b> <b>{st['pending_deposits']}</b>\n"
            f"• <b>Profit Margin:</b> <b>+{float(c.get('profit_pct') or 0):g}%</b>\n"
            f"• <b>UPI ID:</b> <code>{esc(c.get('upi_id') or 'NOT SET')}</code>"
        )
        kb = KB(
            [B(f"💳 Deposits ({st['pending_deposits']})", "ca:deps", style="success")],
            [B("📈 Set Profit %", "ca:profit", style="primary"), B("💳 Set UPI ID", "ca:upi", style="primary")],
            [B("🆘 Support Link", "ca:sup", style="primary"), B("📢 Broadcast", "ca:bc", style="primary")],
            [B("↩️ Main Menu", "cs:home")],
        )
        await safe_edit(target, text, kb)

    @r.message(Command("admin"))
    async def ca_cmd(msg: Message, state: FSMContext) -> None:
        if not is_owner(msg.from_user.id):
            return
        await state.clear()
        await render_ca_home(msg)

    @r.callback_query(F.data == "ca:home")
    async def ca_home(cq: CallbackQuery, state: FSMContext) -> None:
        if not is_owner(cq.from_user.id):
            return
        await state.clear()
        await cq.answer()
        await render_ca_home(cq)

    @r.callback_query(F.data == "ca:deps")
    async def ca_deps(cq: CallbackQuery) -> None:
        if not is_owner(cq.from_user.id):
            return
        try:
            await cq.answer()
        except Exception:
            pass
        deps = db.list_r_pending_deposits(reseller_id)
        if not deps:
            return await safe_edit(cq, "<i>No pending deposits.</i>", KB([B("↩️ Back", "ca:home")]))
        d = deps[0]
        await safe_edit(
            cq,
            f"💳 <b>Deposit #{d['id']}</b>\nUser: <code>{d['user_id']}</code>\nAmount: <b>{fmt_inr(d['amount'])}</b>\nUTR: <code>{esc(d['utr'] or 'SS')}</code>",
            KB([B("✅ Approve", f"ca:ok:{d['id']}", style="success"), B("❌ Reject", f"ca:no:{d['id']}", style="danger")], [B("↩️ Back", "ca:home")]),
        )

    @r.callback_query(F.data.startswith("ca:ok:"))
    async def ca_ok(cq: CallbackQuery) -> None:
        if not is_owner(cq.from_user.id):
            return
        did = int(cq.data.split(":", 2)[2])
        d = db.review_r_deposit_atomic(reseller_id, did, True)
        if not d:
            return await cq.answer("Already handled.", show_alert=True)
        await cq.answer("✅ Approved!")
        try:
            await cq.bot.send_message(d["user_id"], f"🎉 Deposit <b>#{did}</b> ({fmt_inr(d['amount'])}) approved!", parse_mode="HTML")
        except Exception:
            pass
        await ca_deps(cq)

    @r.callback_query(F.data.startswith("ca:no:"))
    async def ca_no(cq: CallbackQuery) -> None:
        if not is_owner(cq.from_user.id):
            return
        did = int(cq.data.split(":", 2)[2])
        d = db.review_r_deposit_atomic(reseller_id, did, False)
        if not d:
            return await cq.answer("Already handled.", show_alert=True)
        await cq.answer("Rejected.")
        await ca_deps(cq)

    @r.callback_query(F.data == "ca:profit")
    async def ca_profit(cq: CallbackQuery, state: FSMContext) -> None:
        if not is_owner(cq.from_user.id):
            return
        await cq.answer()
        await state.set_state(ChildAdm.profit)
        await safe_edit(cq, "Send your custom profit % (0–500):", KB([B("❌ Cancel", "ca:home", style="danger")]))

    @r.message(StateFilter(ChildAdm.profit), F.text)
    async def ca_profit_save(msg: Message, state: FSMContext) -> None:
        if not is_owner(msg.from_user.id):
            return
        try:
            v = round(float(msg.text.replace("%", "").strip()), 2)
            assert 0 <= v <= 500
        except Exception:
            return await msg.answer("❌ Send 0 to 500.")
        db.update_reseller(reseller_id, profit_pct=v)
        await state.clear()
        await msg.answer(f"✅ Profit margin updated to <b>+{v:g}%</b>!", parse_mode="HTML")

    @r.callback_query(F.data == "ca:upi")
    async def ca_upi(cq: CallbackQuery, state: FSMContext) -> None:
        if not is_owner(cq.from_user.id):
            return
        await cq.answer()
        await state.set_state(ChildAdm.upi)
        await safe_edit(cq, "Send your UPI ID (e.g. <code>name@fam</code>):", KB([B("❌ Cancel", "ca:home", style="danger")]))

    @r.message(StateFilter(ChildAdm.upi), F.text)
    async def ca_upi_save(msg: Message, state: FSMContext) -> None:
        if not is_owner(msg.from_user.id):
            return
        upi = msg.text.strip()
        if "@" not in upi:
            return await msg.answer("❌ Invalid UPI ID.")
        db.update_reseller(reseller_id, upi_id=upi)
        await state.clear()
        await msg.answer(f"✅ UPI ID saved: <code>{esc(upi)}</code>", parse_mode="HTML")

    @r.callback_query(F.data == "ca:sup")
    async def ca_sup(cq: CallbackQuery, state: FSMContext) -> None:
        if not is_owner(cq.from_user.id):
            return
        await cq.answer()
        await state.set_state(ChildAdm.support)
        await safe_edit(cq, "Send your Support username/link (e.g. <code>@username</code>):", KB([B("❌ Cancel", "ca:home", style="danger")]))

    @r.message(StateFilter(ChildAdm.support), F.text)
    async def ca_sup_save(msg: Message, state: FSMContext) -> None:
        if not is_owner(msg.from_user.id):
            return
        db.update_reseller(reseller_id, support_link=msg.text.strip())
        await state.clear()
        await msg.answer("✅ Support link saved!")

    @r.callback_query(F.data == "ca:bc")
    async def ca_bc(cq: CallbackQuery, state: FSMContext) -> None:
        if not is_owner(cq.from_user.id):
            return
        await cq.answer()
        await state.set_state(ChildAdm.bc)
        await safe_edit(cq, "Send message to broadcast to your child bot users:", KB([B("❌ Cancel", "ca:home", style="danger")]))

    @r.message(StateFilter(ChildAdm.bc))
    async def ca_bc_send(msg: Message, state: FSMContext) -> None:
        if not is_owner(msg.from_user.id):
            return
        await state.clear()
        uids = db.get_r_all_user_ids(reseller_id)
        sent = 0
        for uid in uids:
            try:
                await msg.copy_to(uid)
                sent += 1
            except Exception:
                pass
            await asyncio.sleep(0.04)
        await msg.answer(f"✅ Sent to {sent}/{len(uids)} users.")

    @r.callback_query(F.data == "cs:noop")
    async def c_noop(cq: CallbackQuery) -> None:
        await cq.answer()

    return r


async def start_child_bot(reseller_id: int, token: str) -> tuple[bool, str]:
    await stop_child_bot(reseller_id)
    try:
        bot = Bot(token.strip(), default=DefaultBotProperties(parse_mode=ParseMode.HTML))
        me = await bot.get_me()
    except Exception as e:
        return False, f"Invalid bot token: {e}"

    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(_build_child_router(reseller_id))

    async def _runner() -> None:
        try:
            await bot.delete_webhook(drop_pending_updates=False)
            log.info("[child] Started @%s for reseller %s", me.username, reseller_id)
            await dp.start_polling(bot, handle_signals=False)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            log.warning("[child] @%s stopped with error: %s", me.username, e)
        finally:
            try:
                await bot.session.close()
            except Exception:
                pass

    task = asyncio.create_task(_runner())
    _RUNNING[int(reseller_id)] = (task, bot)
    db.update_reseller(
        reseller_id,
        bot_token=token.strip(),
        bot_username=me.username or "",
        bot_title=me.first_name or "Telegram Store",
        is_active=1,
    )
    return True, f"@{me.username}"


async def stop_child_bot(reseller_id: int, mark_inactive: bool = False) -> None:
    entry = _RUNNING.pop(int(reseller_id), None)
    if entry:
        task, bot = entry
        task.cancel()
        try:
            await task
        except Exception:
            pass
        try:
            await bot.session.close()
        except Exception:
            pass
    if mark_inactive:
        db.update_reseller(reseller_id, is_active=0)


async def start_all_active() -> None:
    for r in db.list_running_resellers():
        ok, info = await start_child_bot(r["owner_id"], r["bot_token"])
        log.info("[child] Auto-start reseller=%s ok=%s info=%s", r["owner_id"], ok, info)


async def stop_all() -> None:
    for rid in list(_RUNNING.keys()):
        await stop_child_bot(rid, mark_inactive=False)
