"""Thread-safe WAL SQLite persistence for TG_X_STOREZBOT (Account Store TG edition)."""
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any, Optional

import config

_LOCK = threading.RLock()
_CONN: Optional[sqlite3.Connection] = None


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _conn() -> sqlite3.Connection:
    global _CONN
    if _CONN is None:
        db_dir = os.path.dirname(os.path.abspath(config.SQLITE_PATH))
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir, exist_ok=True)
        c = sqlite3.connect(config.SQLITE_PATH, check_same_thread=False, timeout=15)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        _CONN = c
    return _CONN


def _default_force_channels() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for idx, cid in enumerate(config.CHECK_CHANNELS):
        url = config.JOIN_URLS[idx] if idx < len(config.JOIN_URLS) else ""
        title = f"Channel {idx + 1}"
        if "t.me/" in url and "+" not in url:
            part = url.split("t.me/", 1)[1].strip("/").split("?")[0]
            if part:
                title = f"@{part}"
        out.append({"chat_id": cid, "title": title, "url": url})
    return out


DEFAULT_SETTINGS: dict[str, Any] = {
    "bot_title": config.BOT_TITLE,
    "support_link": config.SUPPORT_LINK,
    "upi_id": config.UPI_ID,
    "upi_name": config.UPI_NAME,
    "qr_file_id": "",
    "banner_file_id": "",
    "maintenance": False,
    "force_channels": _default_force_channels(),
    "log_channels": list(config.LOG_CHANNELS),
    "extra_admins": [],
    "server1_enabled": True,
    "server2_enabled": True,
    "server3_enabled": True,
    "lsz_api_url": config.LSZ_API_URL,
    "lsz_api_token": config.LSZ_API_TOKEN,
    "lsz_inr_rate": config.LSZ_INR_RATE,
    "lsz_extra_inr": config.LSZ_EXTRA_INR,
    "lsz_profit_pct": config.LSZ_PROFIT_PCT,
    "country_prices": {},
    "server2_balance_id": 0,
    "panel_premium_only": True,
    "panel_my_items_only": False,
    "panel_min_premium_days": 15,
    "panel_short_max_days": 2,
    "panel_short_max_price_inr": 20.0,
    "reseller_enabled": True,
    "reseller_fee": 200.0,
    "reseller_tutorial_url": "",
    "ref_bonus_pct": 5.0,
    "vip_enabled": True,
    "vip_plans": {
        "silver": {"name": "Silver VIP", "price": 199.0, "days": 30, "discount_pct": 3.0, "badge": "🥈 SILVER VIP", "perks": "3% off every order • Priority OTP • Silver badge"},
        "gold": {"name": "Gold VIP", "price": 499.0, "days": 30, "discount_pct": 7.0, "badge": "🥇 GOLD VIP", "perks": "7% off every order • Priority Support • Gold badge"},
        "diamond": {"name": "Diamond VIP", "price": 999.0, "days": 30, "discount_pct": 12.0, "badge": "💎 DIAMOND VIP", "perks": "12% off every order • VIP Drop Alerts • Diamond badge"},
    },
    "custom_emojis": {},
}


def init_db() -> None:
    with _LOCK:
        c = _conn()
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL DEFAULT '',
                balance REAL NOT NULL DEFAULT 0.0,
                lang TEXT NOT NULL DEFAULT 'en',
                total_deposited REAL NOT NULL DEFAULT 0.0,
                total_spent REAL NOT NULL DEFAULT 0.0,
                is_banned INTEGER NOT NULL DEFAULT 0,
                joined_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS deposits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                utr TEXT NOT NULL DEFAULT '',
                screenshot_file_id TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                reviewed_by INTEGER,
                created_at TEXT NOT NULL,
                reviewed_at TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_deposits_utr_unique
                ON deposits(utr) WHERE utr != '';
            CREATE INDEX IF NOT EXISTS idx_deposits_status ON deposits(status);

            CREATE TABLE IF NOT EXISTS stock (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                server TEXT NOT NULL,
                country_code TEXT NOT NULL,
                country_name TEXT NOT NULL,
                title TEXT NOT NULL,
                phone TEXT NOT NULL DEFAULT '',
                login_info TEXT NOT NULL,
                price REAL NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'available',
                buyer_id INTEGER,
                order_id INTEGER,
                created_at TEXT NOT NULL,
                sold_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_stock_srv_status ON stock(server, status, country_code);

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                server TEXT NOT NULL,
                item_ref TEXT NOT NULL DEFAULT '',
                country_code TEXT NOT NULL DEFAULT '',
                country_name TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                price REAL NOT NULL,
                credentials TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'delivered',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id, id DESC);
            CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(id DESC);

            CREATE TABLE IF NOT EXISTS resellers (
                owner_id INTEGER PRIMARY KEY,
                bot_token TEXT NOT NULL DEFAULT '',
                bot_username TEXT NOT NULL DEFAULT '',
                bot_title TEXT NOT NULL DEFAULT '',
                profit_pct REAL NOT NULL DEFAULT 15.0,
                upi_id TEXT NOT NULL DEFAULT '',
                qr_file_id TEXT NOT NULL DEFAULT '',
                support_link TEXT NOT NULL DEFAULT '',
                main_channel TEXT NOT NULL DEFAULT '',
                sales_channel TEXT NOT NULL DEFAULT '',
                proof_channel TEXT NOT NULL DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 0,
                activated_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reseller_users (
                reseller_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL DEFAULT '',
                balance REAL NOT NULL DEFAULT 0.0,
                total_deposited REAL NOT NULL DEFAULT 0.0,
                total_spent REAL NOT NULL DEFAULT 0.0,
                joined_at TEXT NOT NULL,
                PRIMARY KEY (reseller_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS reseller_deposits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reseller_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                utr TEXT NOT NULL DEFAULT '',
                screenshot_file_id TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                reviewed_at TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_r_deposits_utr
                ON reseller_deposits(reseller_id, utr) WHERE utr != '';
            CREATE INDEX IF NOT EXISTS idx_r_deposits_status ON reseller_deposits(reseller_id, status);

            CREATE TABLE IF NOT EXISTS reseller_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reseller_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                parent_order_id INTEGER,
                server TEXT NOT NULL,
                item_ref TEXT NOT NULL DEFAULT '',
                country_code TEXT NOT NULL DEFAULT '',
                country_name TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                wholesale_price REAL NOT NULL,
                sell_price REAL NOT NULL,
                credentials TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'delivered',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_r_orders_user ON reseller_orders(reseller_id, user_id, id DESC);

            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL DEFAULT 'General',
                subject TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tickets_user ON tickets(user_id, id DESC);
            CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status, id DESC);

            CREATE TABLE IF NOT EXISTS ticket_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER NOT NULL,
                sender_role TEXT NOT NULL,
                sender_id INTEGER NOT NULL,
                message TEXT NOT NULL,
                photo_file_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tkt_msgs ON ticket_messages(ticket_id, id ASC);

            CREATE TABLE IF NOT EXISTS promo_codes (
                code TEXT PRIMARY KEY,
                amount REAL NOT NULL,
                max_uses INTEGER NOT NULL DEFAULT 1,
                used_count INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_by INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS promo_redemptions (
                code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                redeemed_at TEXT NOT NULL,
                PRIMARY KEY (code, user_id)
            );
            """
        )
        # Safe auto-migrations for new VIP / referral / settings columns on existing DBs
        u_cols = {str(r["name"]) for r in c.execute("PRAGMA table_info(users)").fetchall()}
        migrations = [
            ("vip_tier", "TEXT NOT NULL DEFAULT 'none'"),
            ("vip_expires_at", "TEXT"),
            ("referred_by", "INTEGER"),
            ("ref_earned", "REAL NOT NULL DEFAULT 0.0"),
            ("notif_enabled", "INTEGER NOT NULL DEFAULT 1"),
        ]
        for col, ddl in migrations:
            if col not in u_cols:
                c.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")

        for k, v in DEFAULT_SETTINGS.items():
            c.execute(
                "INSERT OR IGNORE INTO settings (key, value_json) VALUES (?, ?)",
                (k, json.dumps(v)),
            )
        c.commit()


# ==================== Settings ====================

def get_setting(key: str, default: Any = None) -> Any:
    with _LOCK:
        row = _conn().execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
        if not row:
            return default if default is not None else DEFAULT_SETTINGS.get(key)
        try:
            return json.loads(row["value_json"])
        except Exception:
            return default


def set_setting(key: str, value: Any) -> None:
    with _LOCK:
        c = _conn()
        c.execute(
            "INSERT INTO settings (key, value_json) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
            (key, json.dumps(value)),
        )
        c.commit()


def is_owner(user_id: int) -> bool:
    return int(user_id) == int(config.OWNER_ID)


def get_all_admin_ids() -> list[int]:
    extras = get_setting("extra_admins", []) or []
    out = list(config.ADMIN_IDS)
    for x in extras:
        try:
            xi = int(x)
            if xi not in out:
                out.append(xi)
        except Exception:
            continue
    return out


def is_admin(user_id: int) -> bool:
    return int(user_id) in get_all_admin_ids()


def get_lsz_config() -> tuple[str, str, float]:
    url = str(get_setting("lsz_api_url", "") or config.LSZ_API_URL or "https://prod-api.lzt.market").rstrip("/")
    tok = str(config.LSZ_API_TOKEN or get_setting("lsz_api_token", "") or "").strip()
    if get_setting("lsz_api_token", ""):
        # Admin panel override takes precedence if explicitly saved
        tok = str(get_setting("lsz_api_token", "")).strip()
    rate = float(get_setting("lsz_inr_rate", config.LSZ_INR_RATE) or 0.0)
    return url, tok, rate


def get_lsz_extra_inr() -> float:
    return float(get_setting("lsz_extra_inr", config.LSZ_EXTRA_INR) or 0.0)


def get_lsz_profit_pct() -> float:
    return float(get_setting("lsz_profit_pct", config.LSZ_PROFIT_PCT) or 0.0)


def get_all_country_prices() -> dict[str, float]:
    raw = get_setting("country_prices", {}) or {}
    return {str(k).upper(): float(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


def get_country_price(cc: str) -> Optional[float]:
    val = get_all_country_prices().get(str(cc or "").upper())
    return float(val) if val is not None else None


def set_country_price(cc: str, price: Optional[float]) -> None:
    prices = get_all_country_prices()
    key = str(cc or "").upper()
    if price is None or price <= 0:
        prices.pop(key, None)
    else:
        prices[key] = round(float(price), 2)
    set_setting("country_prices", prices)


def reset_all_country_prices() -> None:
    set_setting("country_prices", {})


# ==================== Users & Wallet ====================

def upsert_user(user_id: int, name: str, username: str = "") -> tuple[dict[str, Any], bool]:
    """Ensure user row exists and keep display info synced. Returns (user_dict, is_new)."""
    uid = int(user_id)
    uname = (username or "").lstrip("@")
    with _LOCK:
        c = _conn()
        row = c.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        if not row:
            c.execute(
                "INSERT INTO users (user_id, name, username, balance, lang, joined_at) VALUES (?, ?, ?, 0.0, 'en', ?)",
                (uid, (name or "User").strip(), uname, utcnow_iso()),
            )
            c.commit()
            return dict(c.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()), True
        if row["name"] != (name or "User").strip() or row["username"] != uname:
            c.execute(
                "UPDATE users SET name = ?, username = ? WHERE user_id = ?",
                ((name or "User").strip(), uname, uid),
            )
            c.commit()
            row = c.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        return dict(row), False


def get_user(user_id: int) -> Optional[dict[str, Any]]:
    with _LOCK:
        row = _conn().execute("SELECT * FROM users WHERE user_id = ?", (int(user_id),)).fetchone()
        return dict(row) if row else None


def get_user_lang(user_id: int) -> str:
    u = get_user(user_id)
    lang = (u or {}).get("lang") or "en"
    return lang if lang in ("en", "hn", "hi") else "en"


def set_user_lang(user_id: int, lang: str) -> None:
    if lang not in ("en", "hn", "hi"):
        return
    with _LOCK:
        c = _conn()
        c.execute("UPDATE users SET lang = ? WHERE user_id = ?", (lang, int(user_id)))
        c.commit()


def set_user_banned(user_id: int, banned: bool) -> None:
    with _LOCK:
        c = _conn()
        c.execute("UPDATE users SET is_banned = ? WHERE user_id = ?", (1 if banned else 0, int(user_id)))
        c.commit()


def get_balance(user_id: int) -> float:
    u = get_user(user_id)
    return round(float((u or {}).get("balance") or 0.0), 2)


def charge_wallet(user_id: int, amount: float) -> bool:
    amt = round(float(amount), 2)
    if amt <= 0:
        return False
    with _LOCK:
        c = _conn()
        cur = c.execute(
            "UPDATE users SET balance = ROUND(balance - ?, 2), total_spent = ROUND(total_spent + ?, 2) "
            "WHERE user_id = ? AND balance >= ?",
            (amt, amt, int(user_id), amt),
        )
        c.commit()
        return cur.rowcount == 1


def credit_wallet(user_id: int, amount: float, is_deposit: bool = False, refund: bool = False) -> bool:
    amt = round(float(amount), 2)
    if amt <= 0:
        return False
    with _LOCK:
        c = _conn()
        if is_deposit:
            cur = c.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 2), total_deposited = ROUND(total_deposited + ?, 2) WHERE user_id = ?",
                (amt, amt, int(user_id)),
            )
        elif refund:
            cur = c.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 2), total_spent = MAX(0, ROUND(total_spent - ?, 2)) WHERE user_id = ?",
                (amt, amt, int(user_id)),
            )
        else:
            cur = c.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE user_id = ?",
                (amt, int(user_id)),
            )
        c.commit()
        return cur.rowcount == 1


def debit_wallet_admin(user_id: int, amount: float) -> bool:
    amt = round(float(amount), 2)
    if amt <= 0:
        return False
    with _LOCK:
        c = _conn()
        cur = c.execute(
            "UPDATE users SET balance = ROUND(balance - ?, 2) WHERE user_id = ? AND balance >= ?",
            (amt, int(user_id), amt),
        )
        c.commit()
        return cur.rowcount == 1


def search_users(query: str, limit: int = 15) -> list[dict[str, Any]]:
    q = (query or "").strip().lstrip("@")
    with _LOCK:
        c = _conn()
        if q.isdigit():
            rows = c.execute(
                "SELECT * FROM users WHERE user_id = ? ORDER BY joined_at DESC LIMIT ?",
                (int(q), limit),
            ).fetchall()
        else:
            like = f"%{q}%"
            rows = c.execute(
                "SELECT * FROM users WHERE name LIKE ? OR username LIKE ? ORDER BY balance DESC LIMIT ?",
                (like, like, limit),
            ).fetchall()
        return [dict(r) for r in rows]


def list_users_by_balance(page: int = 0, per_page: int = 8) -> tuple[list[dict[str, Any]], int]:
    with _LOCK:
        c = _conn()
        total = int(c.execute("SELECT COUNT(*) FROM users").fetchone()[0])
        rows = c.execute(
            "SELECT * FROM users ORDER BY balance DESC, user_id ASC LIMIT ? OFFSET ?",
            (per_page, max(0, page) * per_page),
        ).fetchall()
        return [dict(r) for r in rows], total


def get_all_user_ids() -> list[int]:
    with _LOCK:
        rows = _conn().execute("SELECT user_id FROM users").fetchall()
        return [int(r["user_id"]) for r in rows]


# ==================== Deposits ====================

def create_deposit(user_id: int, amount: float, utr: str = "", screenshot_file_id: str = "") -> tuple[Optional[dict[str, Any]], str]:
    """Create a pending deposit. Returns (deposit_dict, 'ok' | 'dup_utr' | 'bad_amount')."""
    amt = round(float(amount), 2)
    if amt <= 0:
        return None, "bad_amount"
    utr_clean = (utr or "").strip().upper()
    with _LOCK:
        c = _conn()
        try:
            cur = c.execute(
                "INSERT INTO deposits (user_id, amount, utr, screenshot_file_id, status, created_at) "
                "VALUES (?, ?, ?, ?, 'pending', ?)",
                (int(user_id), amt, utr_clean, screenshot_file_id or "", utcnow_iso()),
            )
            c.commit()
            row = c.execute("SELECT * FROM deposits WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row), "ok"
        except sqlite3.IntegrityError:
            c.rollback()
            return None, "dup_utr"


def list_pending_deposits() -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute("SELECT * FROM deposits WHERE status = 'pending' ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]


def list_user_deposits(user_id: int, limit: int = 5) -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT * FROM deposits WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (int(user_id), limit),
        ).fetchall()
        return [dict(r) for r in rows]


def review_deposit_atomic(deposit_id: int, approved: bool, admin_id: int) -> Optional[dict[str, Any]]:
    """Atomically approve or reject a pending deposit. Credits wallet on approval."""
    status = "approved" if approved else "rejected"
    with _LOCK:
        c = _conn()
        row = c.execute("SELECT * FROM deposits WHERE id = ? AND status = 'pending'", (int(deposit_id),)).fetchone()
        if not row:
            return None
        cur = c.execute(
            "UPDATE deposits SET status = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ? AND status = 'pending'",
            (status, int(admin_id), utcnow_iso(), int(deposit_id)),
        )
        if cur.rowcount != 1:
            c.rollback()
            return None
        if approved:
            amt = round(float(row["amount"]), 2)
            uid = int(row["user_id"])
            c.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 2), total_deposited = ROUND(total_deposited + ?, 2) WHERE user_id = ?",
                (amt, amt, uid),
            )
            # Pay automatic Refer & Earn bonus if user was referred
            pct_row = c.execute("SELECT value_json FROM settings WHERE key = 'ref_bonus_pct'").fetchone()
            try:
                ref_pct = float(json.loads(pct_row["value_json"])) if pct_row else 5.0
            except Exception:
                ref_pct = 5.0
            u_row = c.execute("SELECT referred_by FROM users WHERE user_id = ?", (uid,)).fetchone()
            ref_id = int(u_row["referred_by"]) if u_row and u_row["referred_by"] else 0
            ref_bonus = round(amt * max(0.0, min(50.0, ref_pct)) / 100.0, 2) if (ref_id and ref_id != uid and ref_pct > 0) else 0.0
            if ref_id and ref_bonus > 0:
                c.execute(
                    "UPDATE users SET balance = ROUND(balance + ?, 2), ref_earned = ROUND(ref_earned + ?, 2) WHERE user_id = ?",
                    (ref_bonus, ref_bonus, ref_id),
                )
        else:
            ref_id = 0
            ref_bonus = 0.0
        c.commit()
        out = dict(c.execute("SELECT * FROM deposits WHERE id = ?", (int(deposit_id),)).fetchone())
        if ref_id and ref_bonus > 0:
            out["_ref_id"] = ref_id
            out["_ref_bonus"] = ref_bonus
        return out


# ==================== Stock (Server 1 & Server 3) ====================

def add_stock(
    server: str,
    country_code: str,
    country_name: str,
    title: str,
    login_info: str,
    price: float,
    phone: str = "",
    notes: str = "",
) -> dict[str, Any]:
    srv = server if server in ("s1", "s3") else "s1"
    with _LOCK:
        c = _conn()
        cur = c.execute(
            "INSERT INTO stock (server, country_code, country_name, title, phone, login_info, price, notes, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'available', ?)",
            (
                srv,
                country_code.upper().strip(),
                country_name.strip(),
                title.strip(),
                phone.strip(),
                login_info.strip(),
                round(float(price), 2),
                notes.strip(),
                utcnow_iso(),
            ),
        )
        c.commit()
        return dict(c.execute("SELECT * FROM stock WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_stock_countries(server: str) -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT country_code, country_name, COUNT(*) as cnt, MIN(price) as min_price "
            "FROM stock WHERE server = ? AND status = 'available' "
            "GROUP BY country_code, country_name ORDER BY country_name ASC",
            (server,),
        ).fetchall()
        return [dict(r) for r in rows]


def list_available_stock(server: str, country_code: Optional[str] = None, page: int = 0, per_page: int = 8) -> tuple[list[dict[str, Any]], int]:
    with _LOCK:
        c = _conn()
        if country_code:
            total = int(
                c.execute(
                    "SELECT COUNT(*) FROM stock WHERE server = ? AND status = 'available' AND country_code = ?",
                    (server, country_code.upper()),
                ).fetchone()[0]
            )
            rows = c.execute(
                "SELECT * FROM stock WHERE server = ? AND status = 'available' AND country_code = ? "
                "ORDER BY price ASC, id ASC LIMIT ? OFFSET ?",
                (server, country_code.upper(), per_page, max(0, page) * per_page),
            ).fetchall()
        else:
            total = int(
                c.execute(
                    "SELECT COUNT(*) FROM stock WHERE server = ? AND status = 'available'",
                    (server,),
                ).fetchone()[0]
            )
            rows = c.execute(
                "SELECT * FROM stock WHERE server = ? AND status = 'available' "
                "ORDER BY price ASC, id ASC LIMIT ? OFFSET ?",
                (server, per_page, max(0, page) * per_page),
            ).fetchall()
        return [dict(r) for r in rows], total


def get_stock_item(stock_id: int) -> Optional[dict[str, Any]]:
    with _LOCK:
        row = _conn().execute("SELECT * FROM stock WHERE id = ?", (int(stock_id),)).fetchone()
        return dict(row) if row else None


def delete_stock_item(stock_id: int) -> bool:
    with _LOCK:
        c = _conn()
        cur = c.execute("DELETE FROM stock WHERE id = ? AND status = 'available'", (int(stock_id),))
        c.commit()
        return cur.rowcount == 1


def buy_stock_atomic(user_id: int, stock_id: int) -> tuple[Optional[dict[str, Any]], str]:
    """Atomically reserve stock item, debit user balance, and record order."""
    with _LOCK:
        c = _conn()
        item = c.execute("SELECT * FROM stock WHERE id = ? AND status = 'available'", (int(stock_id),)).fetchone()
        if not item:
            return None, "sold_out"
        orig_price = round(float(item["price"]), 2)
        price, _, _ = apply_vip_discount(user_id, orig_price)
        bal_row = c.execute("SELECT balance FROM users WHERE user_id = ?", (int(user_id),)).fetchone()
        bal = float(bal_row["balance"]) if bal_row else 0.0
        if bal < price:
            return None, "low_balance"
        now = utcnow_iso()
        cur_u = c.execute(
            "UPDATE users SET balance = ROUND(balance - ?, 2), total_spent = ROUND(total_spent + ?, 2) "
            "WHERE user_id = ? AND balance >= ?",
            (price, price, int(user_id), price),
        )
        if cur_u.rowcount != 1:
            c.rollback()
            return None, "low_balance"
        cur_s = c.execute(
            "UPDATE stock SET status = 'sold', buyer_id = ?, sold_at = ? WHERE id = ? AND status = 'available'",
            (int(user_id), now, int(stock_id)),
        )
        if cur_s.rowcount != 1:
            c.rollback()
            return None, "sold_out"
        creds = item["login_info"]
        if item["phone"] and item["phone"] not in creds:
            creds = f"Phone: {item['phone']}\n{creds}"
        cur_o = c.execute(
            "INSERT INTO orders (user_id, server, item_ref, country_code, country_name, title, price, credentials, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'delivered', ?)",
            (
                int(user_id),
                item["server"],
                f"stock:{item['id']}",
                item["country_code"],
                item["country_name"],
                item["title"],
                price,
                creds,
                now,
            ),
        )
        order_id = cur_o.lastrowid
        c.execute("UPDATE stock SET order_id = ? WHERE id = ?", (order_id, int(stock_id)))
        c.commit()
        return dict(c.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()), "ok"


# ==================== Orders & Sales ====================

def create_order(
    user_id: int,
    server: str,
    item_ref: str,
    country_code: str,
    country_name: str,
    title: str,
    price: float,
    credentials: str,
    status: str = "delivered",
) -> dict[str, Any]:
    with _LOCK:
        c = _conn()
        cur = c.execute(
            "INSERT INTO orders (user_id, server, item_ref, country_code, country_name, title, price, credentials, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                int(user_id),
                server,
                str(item_ref),
                str(country_code).upper(),
                str(country_name),
                str(title),
                round(float(price), 2),
                str(credentials),
                status,
                utcnow_iso(),
            ),
        )
        c.commit()
        return dict(c.execute("SELECT * FROM orders WHERE id = ?", (cur.lastrowid,)).fetchone())


def get_order(order_id: int) -> Optional[dict[str, Any]]:
    with _LOCK:
        row = _conn().execute("SELECT * FROM orders WHERE id = ?", (int(order_id),)).fetchone()
        return dict(row) if row else None


def list_user_orders(user_id: int, page: int = 0, per_page: int = 6) -> tuple[list[dict[str, Any]], int]:
    with _LOCK:
        c = _conn()
        total = int(c.execute("SELECT COUNT(*) FROM orders WHERE user_id = ?", (int(user_id),)).fetchone()[0])
        rows = c.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (int(user_id), per_page, max(0, page) * per_page),
        ).fetchall()
        return [dict(r) for r in rows], total


def get_sales_summary() -> dict[str, Any]:
    with _LOCK:
        c = _conn()
        total_orders = int(c.execute("SELECT COUNT(*) FROM orders WHERE status = 'delivered'").fetchone()[0])
        total_revenue = float(
            c.execute("SELECT COALESCE(SUM(price), 0) FROM orders WHERE status = 'delivered'").fetchone()[0]
        )
        s1_stock = int(c.execute("SELECT COUNT(*) FROM stock WHERE server = 's1' AND status = 'available'").fetchone()[0])
        s3_stock = int(c.execute("SELECT COUNT(*) FROM stock WHERE server = 's3' AND status = 'available'").fetchone()[0])
        recent = [
            dict(r)
            for r in c.execute(
                "SELECT id, server, country_code, country_name, price, created_at FROM orders "
                "WHERE status = 'delivered' ORDER BY id DESC LIMIT 6"
            ).fetchall()
        ]
        top_cty = [
            dict(r)
            for r in c.execute(
                "SELECT country_code, country_name, COUNT(*) as cnt FROM orders "
                "WHERE status = 'delivered' AND country_code != '' "
                "GROUP BY country_code, country_name ORDER BY cnt DESC LIMIT 5"
            ).fetchall()
        ]
        return {
            "total_orders": total_orders,
            "total_revenue": round(total_revenue, 2),
            "s1_stock": s1_stock,
            "s3_stock": s3_stock,
            "recent": recent,
            "top_countries": top_cty,
        }


def get_global_stats() -> dict[str, Any]:
    with _LOCK:
        c = _conn()
        total_users = int(c.execute("SELECT COUNT(*) FROM users").fetchone()[0])
        total_bal = float(c.execute("SELECT COALESCE(SUM(balance), 0) FROM users").fetchone()[0])
        total_orders = int(c.execute("SELECT COUNT(*) FROM orders WHERE status = 'delivered'").fetchone()[0])
        pending_deps = int(c.execute("SELECT COUNT(*) FROM deposits WHERE status = 'pending'").fetchone()[0])
        s1_avail = int(c.execute("SELECT COUNT(*) FROM stock WHERE server = 's1' AND status = 'available'").fetchone()[0])
        s3_avail = int(c.execute("SELECT COUNT(*) FROM stock WHERE server = 's3' AND status = 'available'").fetchone()[0])
        total_resellers = int(c.execute("SELECT COUNT(*) FROM resellers").fetchone()[0])
        return {
            "total_users": total_users,
            "total_balance": round(total_bal, 2),
            "total_orders": total_orders,
            "pending_deposits": pending_deps,
            "s1_stock": s1_avail,
            "s3_stock": s3_avail,
            "total_resellers": total_resellers,
        }


# ==================== Reseller Program & Child Bots ====================

def get_reseller(owner_id: int) -> Optional[dict[str, Any]]:
    with _LOCK:
        row = _conn().execute("SELECT * FROM resellers WHERE owner_id = ?", (int(owner_id),)).fetchone()
        return dict(row) if row else None


def activate_reseller_atomic(owner_id: int, fee: float) -> tuple[Optional[dict[str, Any]], str]:
    """Atomically charge the one-time reseller fee and unlock the child bot panel."""
    uid = int(owner_id)
    amt = round(max(0.0, float(fee)), 2)
    with _LOCK:
        c = _conn()
        existing = c.execute("SELECT * FROM resellers WHERE owner_id = ?", (uid,)).fetchone()
        if existing:
            return dict(existing), "already_active"
        if amt > 0:
            cur_u = c.execute(
                "UPDATE users SET balance = ROUND(balance - ?, 2), total_spent = ROUND(total_spent + ?, 2) "
                "WHERE user_id = ? AND balance >= ?",
                (amt, amt, uid, amt),
            )
            if cur_u.rowcount != 1:
                c.rollback()
                return None, "low_balance"
        now = utcnow_iso()
        c.execute(
            "INSERT INTO resellers (owner_id, profit_pct, is_active, activated_at, updated_at) "
            "VALUES (?, 15.0, 0, ?, ?)",
            (uid, now, now),
        )
        c.commit()
        return dict(c.execute("SELECT * FROM resellers WHERE owner_id = ?", (uid,)).fetchone()), "ok"


def update_reseller(owner_id: int, **fields: Any) -> Optional[dict[str, Any]]:
    allowed = {
        "bot_token", "bot_username", "bot_title", "profit_pct", "upi_id",
        "qr_file_id", "support_link", "main_channel", "sales_channel",
        "proof_channel", "is_active",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_reseller(owner_id)
    updates["updated_at"] = utcnow_iso()
    cols = ", ".join(f"{k} = ?" for k in updates.keys())
    vals = list(updates.values()) + [int(owner_id)]
    with _LOCK:
        c = _conn()
        c.execute(f"UPDATE resellers SET {cols} WHERE owner_id = ?", vals)
        c.commit()
        row = c.execute("SELECT * FROM resellers WHERE owner_id = ?", (int(owner_id),)).fetchone()
        return dict(row) if row else None


def list_resellers() -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute("SELECT * FROM resellers ORDER BY activated_at DESC").fetchall()
        return [dict(r) for r in rows]


def list_running_resellers() -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT * FROM resellers WHERE is_active = 1 AND bot_token != ''"
        ).fetchall()
        return [dict(r) for r in rows]


def get_reseller_stats(reseller_id: int) -> dict[str, Any]:
    rid = int(reseller_id)
    with _LOCK:
        c = _conn()
        u_cnt = int(c.execute("SELECT COUNT(*) FROM reseller_users WHERE reseller_id = ?", (rid,)).fetchone()[0])
        o_cnt = int(c.execute("SELECT COUNT(*) FROM reseller_orders WHERE reseller_id = ? AND status = 'delivered'", (rid,)).fetchone()[0])
        p_deps = int(c.execute("SELECT COUNT(*) FROM reseller_deposits WHERE reseller_id = ? AND status = 'pending'", (rid,)).fetchone()[0])
        rev = float(c.execute("SELECT COALESCE(SUM(sell_price), 0) FROM reseller_orders WHERE reseller_id = ? AND status = 'delivered'", (rid,)).fetchone()[0])
        cost = float(c.execute("SELECT COALESCE(SUM(wholesale_price), 0) FROM reseller_orders WHERE reseller_id = ? AND status = 'delivered'", (rid,)).fetchone()[0])
        return {
            "users": u_cnt,
            "orders": o_cnt,
            "pending_deposits": p_deps,
            "revenue": round(rev, 2),
            "profit": round(rev - cost, 2),
        }


def upsert_r_user(reseller_id: int, user_id: int, name: str, username: str = "") -> dict[str, Any]:
    rid, uid = int(reseller_id), int(user_id)
    uname = (username or "").lstrip("@")
    with _LOCK:
        c = _conn()
        row = c.execute(
            "SELECT * FROM reseller_users WHERE reseller_id = ? AND user_id = ?", (rid, uid)
        ).fetchone()
        if not row:
            c.execute(
                "INSERT INTO reseller_users (reseller_id, user_id, name, username, balance, joined_at) "
                "VALUES (?, ?, ?, ?, 0.0, ?)",
                (rid, uid, (name or "User").strip(), uname, utcnow_iso()),
            )
            c.commit()
            row = c.execute(
                "SELECT * FROM reseller_users WHERE reseller_id = ? AND user_id = ?", (rid, uid)
            ).fetchone()
        elif row["name"] != (name or "User").strip() or row["username"] != uname:
            c.execute(
                "UPDATE reseller_users SET name = ?, username = ? WHERE reseller_id = ? AND user_id = ?",
                ((name or "User").strip(), uname, rid, uid),
            )
            c.commit()
            row = c.execute(
                "SELECT * FROM reseller_users WHERE reseller_id = ? AND user_id = ?", (rid, uid)
            ).fetchone()
        return dict(row)


def get_r_balance(reseller_id: int, user_id: int) -> float:
    with _LOCK:
        row = _conn().execute(
            "SELECT balance FROM reseller_users WHERE reseller_id = ? AND user_id = ?",
            (int(reseller_id), int(user_id)),
        ).fetchone()
        return round(float(row["balance"]) if row else 0.0, 2)


def charge_r_wallet(reseller_id: int, user_id: int, amount: float) -> bool:
    amt = round(float(amount), 2)
    if amt <= 0:
        return False
    with _LOCK:
        c = _conn()
        cur = c.execute(
            "UPDATE reseller_users SET balance = ROUND(balance - ?, 2), total_spent = ROUND(total_spent + ?, 2) "
            "WHERE reseller_id = ? AND user_id = ? AND balance >= ?",
            (amt, amt, int(reseller_id), int(user_id), amt),
        )
        c.commit()
        return cur.rowcount == 1


def credit_r_wallet(reseller_id: int, user_id: int, amount: float, refund: bool = False) -> bool:
    amt = round(float(amount), 2)
    if amt <= 0:
        return False
    with _LOCK:
        c = _conn()
        if refund:
            cur = c.execute(
                "UPDATE reseller_users SET balance = ROUND(balance + ?, 2), total_spent = MAX(0, ROUND(total_spent - ?, 2)) "
                "WHERE reseller_id = ? AND user_id = ?",
                (amt, amt, int(reseller_id), int(user_id)),
            )
        else:
            cur = c.execute(
                "UPDATE reseller_users SET balance = ROUND(balance + ?, 2) WHERE reseller_id = ? AND user_id = ?",
                (amt, int(reseller_id), int(user_id)),
            )
        c.commit()
        return cur.rowcount == 1


def create_r_deposit(reseller_id: int, user_id: int, amount: float, utr: str = "", screenshot_file_id: str = "") -> tuple[Optional[dict[str, Any]], str]:
    amt = round(float(amount), 2)
    if amt <= 0:
        return None, "bad_amount"
    utr_clean = (utr or "").strip().upper()
    with _LOCK:
        c = _conn()
        try:
            cur = c.execute(
                "INSERT INTO reseller_deposits (reseller_id, user_id, amount, utr, screenshot_file_id, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (int(reseller_id), int(user_id), amt, utr_clean, screenshot_file_id or "", utcnow_iso()),
            )
            c.commit()
            row = c.execute("SELECT * FROM reseller_deposits WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row), "ok"
        except sqlite3.IntegrityError:
            c.rollback()
            return None, "dup_utr"


def list_r_pending_deposits(reseller_id: int) -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT * FROM reseller_deposits WHERE reseller_id = ? AND status = 'pending' ORDER BY id ASC",
            (int(reseller_id),),
        ).fetchall()
        return [dict(r) for r in rows]


def review_r_deposit_atomic(reseller_id: int, deposit_id: int, approved: bool) -> Optional[dict[str, Any]]:
    status = "approved" if approved else "rejected"
    rid, did = int(reseller_id), int(deposit_id)
    with _LOCK:
        c = _conn()
        row = c.execute(
            "SELECT * FROM reseller_deposits WHERE id = ? AND reseller_id = ? AND status = 'pending'",
            (did, rid),
        ).fetchone()
        if not row:
            return None
        cur = c.execute(
            "UPDATE reseller_deposits SET status = ?, reviewed_at = ? WHERE id = ? AND reseller_id = ? AND status = 'pending'",
            (status, utcnow_iso(), did, rid),
        )
        if cur.rowcount != 1:
            c.rollback()
            return None
        if approved:
            amt = round(float(row["amount"]), 2)
            c.execute(
                "UPDATE reseller_users SET balance = ROUND(balance + ?, 2), total_deposited = ROUND(total_deposited + ?, 2) "
                "WHERE reseller_id = ? AND user_id = ?",
                (amt, amt, rid, int(row["user_id"])),
            )
        c.commit()
        return dict(c.execute("SELECT * FROM reseller_deposits WHERE id = ?", (did,)).fetchone())


def create_r_order(
    reseller_id: int,
    user_id: int,
    server: str,
    item_ref: str,
    country_code: str,
    country_name: str,
    title: str,
    wholesale_price: float,
    sell_price: float,
    credentials: str,
    parent_order_id: Optional[int] = None,
) -> dict[str, Any]:
    with _LOCK:
        c = _conn()
        cur = c.execute(
            "INSERT INTO reseller_orders ("
            "reseller_id, user_id, parent_order_id, server, item_ref, country_code, country_name, "
            "title, wholesale_price, sell_price, credentials, status, created_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'delivered', ?)",
            (
                int(reseller_id),
                int(user_id),
                parent_order_id,
                server,
                str(item_ref),
                str(country_code).upper(),
                str(country_name),
                str(title),
                round(float(wholesale_price), 2),
                round(float(sell_price), 2),
                str(credentials),
                utcnow_iso(),
            ),
        )
        c.commit()
        return dict(c.execute("SELECT * FROM reseller_orders WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_r_orders(reseller_id: int, user_id: int, limit: int = 8) -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT * FROM reseller_orders WHERE reseller_id = ? AND user_id = ? ORDER BY id DESC LIMIT ?",
            (int(reseller_id), int(user_id), limit),
        ).fetchall()
        return [dict(r) for r in rows]


def get_r_order(reseller_id: int, order_id: int) -> Optional[dict[str, Any]]:
    with _LOCK:
        row = _conn().execute(
            "SELECT * FROM reseller_orders WHERE reseller_id = ? AND id = ?",
            (int(reseller_id), int(order_id)),
        ).fetchone()
        return dict(row) if row else None


def get_r_all_user_ids(reseller_id: int) -> list[int]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT user_id FROM reseller_users WHERE reseller_id = ?", (int(reseller_id),)
        ).fetchall()
        return [int(r["user_id"]) for r in rows]


# ==================== VIP Club, Referrals, Tickets, Promo Codes & Leaderboard ====================

def get_vip_plans() -> dict[str, dict[str, Any]]:
    plans = get_setting("vip_plans", None)
    if isinstance(plans, dict) and plans:
        return plans
    return dict(DEFAULT_SETTINGS["vip_plans"])


def get_user_vip(user_id: int) -> tuple[str, Optional[str], float]:
    """Return (active_tier, expires_at_iso, discount_pct). Auto-clears expired VIP."""
    u = get_user(user_id)
    if not u:
        return "none", None, 0.0
    tier = str(u.get("vip_tier") or "none").lower()
    exp = u.get("vip_expires_at")
    if tier == "none":
        return "none", None, 0.0
    if exp:
        try:
            exp_dt = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if exp_dt <= datetime.now(timezone.utc):
                with _LOCK:
                    c = _conn()
                    c.execute("UPDATE users SET vip_tier = 'none', vip_expires_at = NULL WHERE user_id = ?", (int(user_id),))
                    c.commit()
                return "none", None, 0.0
        except Exception:
            pass
    plan = get_vip_plans().get(tier) or {}
    pct = max(0.0, min(50.0, float(plan.get("discount_pct", 0.0) or 0.0)))
    return tier, exp, pct


def apply_vip_discount(user_id: int, price: float) -> tuple[float, float, str]:
    """Return (final_price, discount_amount, tier_key)."""
    orig = round(max(0.0, float(price)), 2)
    tier, _, pct = get_user_vip(user_id)
    if tier == "none" or pct <= 0:
        return orig, 0.0, "none"
    disc = round(orig * pct / 100.0, 2)
    final = round(max(1.0, orig - disc), 2) if orig > 1.0 else orig
    disc = round(orig - final, 2)
    return final, disc, tier


def set_user_vip(user_id: int, tier: str, days: int = 30) -> Optional[str]:
    from datetime import timedelta
    t = str(tier or "none").lower()
    with _LOCK:
        c = _conn()
        if t == "none" or days <= 0:
            c.execute("UPDATE users SET vip_tier = 'none', vip_expires_at = NULL WHERE user_id = ?", (int(user_id),))
            c.commit()
            return None
        row = c.execute("SELECT vip_tier, vip_expires_at FROM users WHERE user_id = ?", (int(user_id),)).fetchone()
        base = datetime.now(timezone.utc)
        if row and str(row["vip_tier"] or "").lower() == t and row["vip_expires_at"]:
            try:
                old_exp = datetime.fromisoformat(str(row["vip_expires_at"]).replace("Z", "+00:00"))
                if old_exp.tzinfo is None:
                    old_exp = old_exp.replace(tzinfo=timezone.utc)
                if old_exp > base:
                    base = old_exp
            except Exception:
                pass
        new_exp = (base + timedelta(days=int(days))).isoformat()
        c.execute("UPDATE users SET vip_tier = ?, vip_expires_at = ? WHERE user_id = ?", (t, new_exp, int(user_id)))
        c.commit()
        return new_exp


def purchase_vip_atomic(user_id: int, tier: str) -> tuple[bool, str, Optional[str]]:
    plans = get_vip_plans()
    plan = plans.get(str(tier or "").lower())
    if not plan:
        return False, "invalid_tier", None
    price = round(float(plan.get("price", 0) or 0), 2)
    days = int(plan.get("days", 30) or 30)
    if price > 0 and not charge_wallet(user_id, price):
        return False, "low_balance", None
    exp = set_user_vip(user_id, tier, days=days)
    return True, "ok", exp


def set_user_notif(user_id: int, enabled: bool) -> None:
    with _LOCK:
        c = _conn()
        c.execute("UPDATE users SET notif_enabled = ? WHERE user_id = ?", (1 if enabled else 0, int(user_id)))
        c.commit()


def attach_referrer(user_id: int, referrer_id: int) -> bool:
    uid, rid = int(user_id), int(referrer_id)
    if not uid or not rid or uid == rid:
        return False
    with _LOCK:
        c = _conn()
        u = c.execute("SELECT referred_by FROM users WHERE user_id = ?", (uid,)).fetchone()
        if not u or u["referred_by"]:
            return False
        ref_exists = c.execute("SELECT 1 FROM users WHERE user_id = ?", (rid,)).fetchone()
        if not ref_exists:
            return False
        c.execute("UPDATE users SET referred_by = ? WHERE user_id = ? AND referred_by IS NULL", (rid, uid))
        c.commit()
        return True


def get_referral_stats(user_id: int) -> dict[str, Any]:
    uid = int(user_id)
    with _LOCK:
        c = _conn()
        cnt = int(c.execute("SELECT COUNT(*) FROM users WHERE referred_by = ?", (uid,)).fetchone()[0])
        u = c.execute("SELECT ref_earned FROM users WHERE user_id = ?", (uid,)).fetchone()
        earned = float(u["ref_earned"]) if u else 0.0
    return {
        "invites": cnt,
        "earned": round(earned, 2),
        "bonus_pct": float(get_setting("ref_bonus_pct", 5.0) or 5.0),
    }


def get_user_order_count(user_id: int) -> int:
    with _LOCK:
        return int(_conn().execute("SELECT COUNT(*) FROM orders WHERE user_id = ?", (int(user_id),)).fetchone()[0])


def get_leaderboard(limit: int = 10) -> dict[str, list[dict[str, Any]]]:
    lim = max(1, min(20, int(limit)))
    with _LOCK:
        c = _conn()
        top_orders = c.execute(
            "SELECT u.user_id, u.name, u.vip_tier, u.total_spent, COUNT(o.id) as ord_cnt "
            "FROM users u LEFT JOIN orders o ON o.user_id = u.user_id "
            "GROUP BY u.user_id HAVING ord_cnt > 0 OR u.total_spent > 0 "
            "ORDER BY ord_cnt DESC, u.total_spent DESC LIMIT ?",
            (lim,),
        ).fetchall()
        top_deps = c.execute(
            "SELECT user_id, name, vip_tier, total_deposited "
            "FROM users WHERE total_deposited > 0 "
            "ORDER BY total_deposited DESC LIMIT ?",
            (lim,),
        ).fetchall()
        return {
            "orders": [dict(r) for r in top_orders],
            "deposits": [dict(r) for r in top_deps],
        }


# ==================== Support Tickets ====================

def create_ticket(user_id: int, category: str, message: str, photo_file_id: str = "") -> dict[str, Any]:
    now = utcnow_iso()
    subj = str(message or "").strip().splitlines()[0][:50] if message else category
    with _LOCK:
        c = _conn()
        cur = c.execute(
            "INSERT INTO tickets (user_id, category, subject, status, created_at, updated_at) "
            "VALUES (?, ?, ?, 'open', ?, ?)",
            (int(user_id), str(category)[:32], subj, now, now),
        )
        tid = int(cur.lastrowid)
        c.execute(
            "INSERT INTO ticket_messages (ticket_id, sender_role, sender_id, message, photo_file_id, created_at) "
            "VALUES (?, 'user', ?, ?, ?, ?)",
            (tid, int(user_id), str(message or "").strip()[:1000], photo_file_id or "", now),
        )
        c.commit()
        return dict(c.execute("SELECT * FROM tickets WHERE id = ?", (tid,)).fetchone())


def add_ticket_message(ticket_id: int, sender_role: str, sender_id: int, message: str, photo_file_id: str = "") -> Optional[dict[str, Any]]:
    now = utcnow_iso()
    with _LOCK:
        c = _conn()
        t = c.execute("SELECT * FROM tickets WHERE id = ?", (int(ticket_id),)).fetchone()
        if not t:
            return None
        new_status = "answered" if sender_role == "admin" else "open"
        c.execute(
            "INSERT INTO ticket_messages (ticket_id, sender_role, sender_id, message, photo_file_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (int(ticket_id), sender_role, int(sender_id), str(message or "").strip()[:1000], photo_file_id or "", now),
        )
        c.execute("UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?", (new_status, now, int(ticket_id)))
        c.commit()
        return dict(c.execute("SELECT * FROM tickets WHERE id = ?", (int(ticket_id),)).fetchone())


def get_ticket(ticket_id: int) -> Optional[dict[str, Any]]:
    with _LOCK:
        row = _conn().execute("SELECT * FROM tickets WHERE id = ?", (int(ticket_id),)).fetchone()
        return dict(row) if row else None


def list_ticket_messages(ticket_id: int, limit: int = 12) -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT * FROM ticket_messages WHERE ticket_id = ? ORDER BY id DESC LIMIT ?",
            (int(ticket_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]


def list_user_tickets(user_id: int, limit: int = 12) -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT * FROM tickets WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (int(user_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]


def list_open_tickets(limit: int = 20) -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT * FROM tickets WHERE status != 'closed' ORDER BY updated_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]


def count_open_tickets() -> int:
    with _LOCK:
        return int(_conn().execute("SELECT COUNT(*) FROM tickets WHERE status = 'open'").fetchone()[0])


def close_ticket(ticket_id: int) -> bool:
    with _LOCK:
        c = _conn()
        cur = c.execute("UPDATE tickets SET status = 'closed', updated_at = ? WHERE id = ?", (utcnow_iso(), int(ticket_id)))
        c.commit()
        return cur.rowcount == 1


# ==================== Promo Codes ====================

def create_promo_code(code: str, amount: float, max_uses: int = 1, created_by: int = 0) -> tuple[bool, str]:
    clean = str(code or "").strip().upper().replace(" ", "")
    amt = round(float(amount or 0), 2)
    uses = max(1, int(max_uses or 1))
    if not clean or len(clean) < 3 or len(clean) > 24:
        return False, "Code must be 3–24 characters."
    if amt <= 0:
        return False, "Amount must be > 0."
    with _LOCK:
        c = _conn()
        try:
            c.execute(
                "INSERT INTO promo_codes (code, amount, max_uses, used_count, is_active, created_by, created_at) "
                "VALUES (?, ?, ?, 0, 1, ?, ?)",
                (clean, amt, uses, int(created_by), utcnow_iso()),
            )
            c.commit()
            return True, clean
        except sqlite3.IntegrityError:
            c.rollback()
            return False, "Code already exists."


def list_promo_codes(limit: int = 20) -> list[dict[str, Any]]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT * FROM promo_codes ORDER BY created_at DESC LIMIT ?", (int(limit),)
        ).fetchall()
        return [dict(r) for r in rows]


def delete_promo_code(code: str) -> bool:
    clean = str(code or "").strip().upper()
    with _LOCK:
        c = _conn()
        cur = c.execute("DELETE FROM promo_codes WHERE code = ?", (clean,))
        c.commit()
        return cur.rowcount == 1


def redeem_promo_atomic(user_id: int, code: str) -> tuple[bool, str, float]:
    clean = str(code or "").strip().upper().replace(" ", "")
    uid = int(user_id)
    if not clean:
        return False, "Enter a valid promo code.", 0.0
    with _LOCK:
        c = _conn()
        p = c.execute("SELECT * FROM promo_codes WHERE code = ? AND is_active = 1", (clean,)).fetchone()
        if not p:
            return False, "❌ Invalid or expired promo code.", 0.0
        if int(p["used_count"]) >= int(p["max_uses"]):
            return False, "❌ Promo code usage limit reached.", 0.0
        dup = c.execute("SELECT 1 FROM promo_redemptions WHERE code = ? AND user_id = ?", (clean, uid)).fetchone()
        if dup:
            return False, "⚠️ You already redeemed this promo code.", 0.0
        amt = round(float(p["amount"]), 2)
        cur = c.execute(
            "UPDATE promo_codes SET used_count = used_count + 1 WHERE code = ? AND used_count < max_uses",
            (clean,),
        )
        if cur.rowcount != 1:
            c.rollback()
            return False, "❌ Promo code exhausted.", 0.0
        c.execute(
            "INSERT INTO promo_redemptions (code, user_id, amount, redeemed_at) VALUES (?, ?, ?, ?)",
            (clean, uid, amt, utcnow_iso()),
        )
        c.execute("UPDATE users SET balance = ROUND(balance + ?, 2) WHERE user_id = ?", (amt, uid))
        c.commit()
        return True, f"🎉 Redeemed <b>{clean}</b>!", amt

