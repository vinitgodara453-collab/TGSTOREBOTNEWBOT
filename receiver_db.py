"""Thread-safe SQLite module for the integrated TgStore Reciever / Seller Desk.

Reuses db._LOCK, db._conn(), settings, and users.balance atomically so sellers
can either withdraw earnings (UPI/Bank/USDT) or spend them directly in the store.
"""
import secrets
import string
from typing import Any, Optional

import db

DEFAULT_MIN_WITHDRAW = 50.0

DEFAULT_RATES = [
    {"code": "IN", "flag": "🇮🇳", "country": "India", "rate": 25.0, "tier": "Standard", "note": "Verified listing"},
    {"code": "US", "flag": "🇺🇸", "country": "USA", "rate": 45.0, "tier": "High Demand", "note": "Verified listing"},
    {"code": "GB", "flag": "🇬🇧", "country": "United Kingdom", "rate": 60.0, "tier": "Premium", "note": "Verified listing"},
    {"code": "CA", "flag": "🇨🇦", "country": "Canada", "rate": 50.0, "tier": "Premium", "note": "Verified listing"},
    {"code": "DE", "flag": "🇩🇪", "country": "Germany", "rate": 70.0, "tier": "Premium", "note": "Verified listing"},
    {"code": "ID", "flag": "🇮🇩", "country": "Indonesia", "rate": 20.0, "tier": "Standard", "note": "Active demand"},
    {"code": "PH", "flag": "🇵🇭", "country": "Philippines", "rate": 22.0, "tier": "Standard", "note": "Active demand"},
    {"code": "BD", "flag": "🇧🇩", "country": "Bangladesh", "rate": 18.0, "tier": "Standard", "note": "Active demand"},
    {"code": "NP", "flag": "🇳🇵", "country": "Nepal", "rate": 20.0, "tier": "Standard", "note": "Active demand"},
    {"code": "NG", "flag": "🇳🇬", "country": "Nigeria", "rate": 24.0, "tier": "Standard", "note": "Active demand"},
    {"code": "KE", "flag": "🇰🇪", "country": "Kenya", "rate": 28.0, "tier": "Standard", "note": "Active demand"},
    {"code": "RU", "flag": "🇷🇺", "country": "Russia", "rate": 55.0, "tier": "High Demand", "note": "Verified listing"},
    {"code": "BR", "flag": "🇧🇷", "country": "Brazil", "rate": 32.0, "tier": "Standard", "note": "Active demand"},
    {"code": "TR", "flag": "🇹🇷", "country": "Turkey", "rate": 35.0, "tier": "High Demand", "note": "Active demand"},
    {"code": "AE", "flag": "🇦🇪", "country": "UAE", "rate": 65.0, "tier": "Premium", "note": "Verified listing"},
    {"code": "MY", "flag": "🇲🇾", "country": "Malaysia", "rate": 30.0, "tier": "Standard", "note": "Active demand"},
]


def _gen_ref(prefix: str, length: int = 8) -> str:
    chars = string.ascii_uppercase + string.digits
    return prefix + "-" + "".join(secrets.choice(chars) for _ in range(max(5, length - len(prefix))))


def init_db() -> None:
    """Create Receiver Desk tables & seed default rates (idempotent)."""
    with db._LOCK:
        c = db._conn()
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS receiver_rates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                flag TEXT NOT NULL DEFAULT '🌍',
                country TEXT NOT NULL,
                rate REAL NOT NULL,
                tier TEXT NOT NULL DEFAULT 'Standard',
                note TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS receiver_listings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ref TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL,
                country_code TEXT NOT NULL,
                country_name TEXT NOT NULL,
                flag TEXT NOT NULL DEFAULT '🌍',
                tier TEXT NOT NULL DEFAULT 'Standard',
                label TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                quoted_rate REAL NOT NULL,
                proof_file_id TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                admin_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                reviewed_at TEXT,
                reviewed_by INTEGER
            );

            CREATE TABLE IF NOT EXISTS receiver_withdrawals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ref TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL,
                method TEXT NOT NULL,
                destination TEXT NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                admin_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                reviewed_at TEXT,
                reviewed_by INTEGER
            );

            CREATE TABLE IF NOT EXISTS receiver_wallet_tx (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                tx_type TEXT NOT NULL,
                amount REAL NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                ref TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_rcv_lst_user ON receiver_listings(user_id);
            CREATE INDEX IF NOT EXISTS idx_rcv_lst_status ON receiver_listings(status);
            CREATE INDEX IF NOT EXISTS idx_rcv_wd_user ON receiver_withdrawals(user_id);
            CREATE INDEX IF NOT EXISTS idx_rcv_wd_status ON receiver_withdrawals(status);
            CREATE INDEX IF NOT EXISTS idx_rcv_tx_user ON receiver_wallet_tx(user_id);
            """
        )

        if c.execute("SELECT COUNT(*) FROM receiver_rates").fetchone()[0] == 0:
            now_iso = db.utcnow_iso()
            for r in DEFAULT_RATES:
                c.execute(
                    "INSERT INTO receiver_rates (code, flag, country, rate, tier, note, active, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
                    (r["code"], r["flag"], r["country"], float(r["rate"]), r["tier"], r["note"], now_iso),
                )
        c.commit()

    if db.get_setting("rcv_min_withdraw") is None:
        db.set_setting("rcv_min_withdraw", DEFAULT_MIN_WITHDRAW)


def get_min_withdraw() -> float:
    try:
        val = float(db.get_setting("rcv_min_withdraw", DEFAULT_MIN_WITHDRAW) or DEFAULT_MIN_WITHDRAW)
        return max(1.0, round(val, 2))
    except Exception:
        return DEFAULT_MIN_WITHDRAW


# ==================== Rates ====================

def list_rates(*, active_only: bool = True) -> list[dict[str, Any]]:
    with db._LOCK:
        if active_only:
            rows = db._conn().execute(
                "SELECT * FROM receiver_rates WHERE active = 1 ORDER BY rate DESC, country ASC"
            ).fetchall()
        else:
            rows = db._conn().execute(
                "SELECT * FROM receiver_rates ORDER BY active DESC, rate DESC, country ASC"
            ).fetchall()
        return [dict(r) for r in rows]


def get_rate_by_code(code: str) -> Optional[dict[str, Any]]:
    with db._LOCK:
        row = db._conn().execute(
            "SELECT * FROM receiver_rates WHERE UPPER(code) = UPPER(?)",
            (str(code).strip(),),
        ).fetchone()
        return dict(row) if row else None


def upsert_rate(code: str, flag: str, country: str, rate: float, tier: str = "Standard", note: str = "") -> dict[str, Any]:
    clean_code = str(code).strip().upper()[:8]
    with db._LOCK:
        c = db._conn()
        c.execute(
            "INSERT INTO receiver_rates (code, flag, country, rate, tier, note, active, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 1, ?) "
            "ON CONFLICT(code) DO UPDATE SET "
            "flag = excluded.flag, country = excluded.country, rate = excluded.rate, "
            "tier = excluded.tier, note = excluded.note, active = 1, updated_at = excluded.updated_at",
            (
                clean_code,
                (flag or "🌍")[:8],
                str(country).strip()[:40],
                round(float(rate), 2),
                str(tier or "Standard").strip()[:24],
                str(note or "").strip()[:80],
                db.utcnow_iso(),
            ),
        )
        c.commit()
        return dict(c.execute("SELECT * FROM receiver_rates WHERE code = ?", (clean_code,)).fetchone())


def toggle_rate_active(code: str) -> Optional[dict[str, Any]]:
    clean = str(code).strip().upper()
    with db._LOCK:
        c = db._conn()
        row = c.execute("SELECT * FROM receiver_rates WHERE code = ?", (clean,)).fetchone()
        if not row:
            return None
        new_active = 0 if row["active"] else 1
        c.execute(
            "UPDATE receiver_rates SET active = ?, updated_at = ? WHERE code = ?",
            (new_active, db.utcnow_iso(), clean),
        )
        c.commit()
        return dict(c.execute("SELECT * FROM receiver_rates WHERE code = ?", (clean,)).fetchone())


# ==================== Listings ====================

def create_listing(
    user_id: int,
    country_code: str,
    country_name: str,
    flag: str,
    tier: str,
    label: str,
    details: str,
    quoted_rate: float,
    proof_file_id: str = "",
) -> dict[str, Any]:
    with db._LOCK:
        c = db._conn()
        ref = _gen_ref("LST", 9)
        while c.execute("SELECT 1 FROM receiver_listings WHERE ref = ?", (ref,)).fetchone():
            ref = _gen_ref("LST", 9)
        cur = c.execute(
            "INSERT INTO receiver_listings "
            "(ref, user_id, country_code, country_name, flag, tier, label, details, quoted_rate, proof_file_id, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
            (
                ref,
                int(user_id),
                str(country_code).upper()[:8],
                str(country_name)[:40],
                (flag or "🌍")[:8],
                str(tier or "Standard")[:24],
                str(label).strip()[:60],
                str(details or "").strip()[:300],
                round(float(quoted_rate), 2),
                str(proof_file_id or ""),
                db.utcnow_iso(),
            ),
        )
        c.commit()
        return dict(c.execute("SELECT * FROM receiver_listings WHERE id = ?", (cur.lastrowid,)).fetchone())


def get_listing(listing_id: int) -> Optional[dict[str, Any]]:
    with db._LOCK:
        row = db._conn().execute(
            "SELECT * FROM receiver_listings WHERE id = ?",
            (int(listing_id),),
        ).fetchone()
        return dict(row) if row else None


def list_user_listings(user_id: int, limit: int = 20) -> list[dict[str, Any]]:
    with db._LOCK:
        rows = db._conn().execute(
            "SELECT * FROM receiver_listings WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (int(user_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]


def list_pending_listings(limit: int = 20) -> list[dict[str, Any]]:
    with db._LOCK:
        rows = db._conn().execute(
            "SELECT * FROM receiver_listings WHERE status IN ('pending', 'reviewing') "
            "ORDER BY CASE status WHEN 'reviewing' THEN 0 ELSE 1 END, id ASC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]


def mark_listing_reviewing(listing_id: int, admin_id: int) -> Optional[dict[str, Any]]:
    """Move a pending listing into 'reviewing' escrow stage."""
    with db._LOCK:
        c = db._conn()
        cur = c.execute(
            "UPDATE receiver_listings SET status = 'reviewing', reviewed_by = ? "
            "WHERE id = ? AND status = 'pending'",
            (int(admin_id), int(listing_id)),
        )
        if cur.rowcount == 0:
            return None
        c.commit()
        return dict(c.execute("SELECT * FROM receiver_listings WHERE id = ?", (int(listing_id),)).fetchone())


def cancel_user_listing(listing_id: int, user_id: int) -> bool:
    with db._LOCK:
        c = db._conn()
        cur = c.execute(
            "UPDATE receiver_listings SET status = 'cancelled', reviewed_at = ? "
            "WHERE id = ? AND user_id = ? AND status = 'pending'",
            (db.utcnow_iso(), int(listing_id), int(user_id)),
        )
        c.commit()
        return cur.rowcount > 0


def review_listing(listing_id: int, approved: bool, admin_id: int, note: str = "") -> Optional[dict[str, Any]]:
    """Atomically approve (credit shared users.balance) or reject a pending/reviewing listing."""
    with db._LOCK:
        c = db._conn()
        row = c.execute("SELECT * FROM receiver_listings WHERE id = ?", (int(listing_id),)).fetchone()
        if not row or row["status"] not in ("pending", "reviewing"):
            return None
        new_status = "approved" if approved else "rejected"
        now_iso = db.utcnow_iso()
        cur = c.execute(
            "UPDATE receiver_listings SET status = ?, admin_note = ?, reviewed_at = ?, reviewed_by = ? "
            "WHERE id = ? AND status IN ('pending', 'reviewing')",
            (new_status, str(note or "")[:120], now_iso, int(admin_id), int(listing_id)),
        )
        if cur.rowcount == 0:
            return None
        if approved:
            amt = round(float(row["quoted_rate"]), 2)
            c.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE user_id = ?",
                (amt, int(row["user_id"])),
            )
            c.execute(
                "INSERT INTO receiver_wallet_tx (user_id, tx_type, amount, note, ref, created_at) "
                "VALUES (?, 'credit', ?, ?, ?, ?)",
                (
                    int(row["user_id"]),
                    amt,
                    f"Listing approved: {row['flag']} {row['country_name']}",
                    row["ref"],
                    now_iso,
                ),
            )
        c.commit()
        return dict(c.execute("SELECT * FROM receiver_listings WHERE id = ?", (int(listing_id),)).fetchone())


# ==================== Withdrawals ====================

def create_withdrawal(
    user_id: int,
    method: str,
    destination: str,
    amount: float,
) -> tuple[bool, Optional[dict[str, Any]], str]:
    """Atomically hold shared users.balance & create pending withdrawal request."""
    uid = int(user_id)
    amt = round(float(amount), 2)
    min_wd = get_min_withdraw()
    if amt < min_wd:
        return False, None, f"Minimum withdrawal is ₹{min_wd:g}."
    with db._LOCK:
        c = db._conn()
        cur = c.execute(
            "UPDATE users SET balance = ROUND(balance - ?, 2) WHERE user_id = ? AND balance >= ?",
            (amt, uid, amt),
        )
        if cur.rowcount == 0:
            return False, None, "Insufficient wallet balance."
        ref = _gen_ref("WD", 8)
        while c.execute("SELECT 1 FROM receiver_withdrawals WHERE ref = ?", (ref,)).fetchone():
            ref = _gen_ref("WD", 8)
        now_iso = db.utcnow_iso()
        ins = c.execute(
            "INSERT INTO receiver_withdrawals (ref, user_id, method, destination, amount, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
            (ref, uid, str(method)[:24], str(destination).strip()[:120], amt, now_iso),
        )
        c.execute(
            "INSERT INTO receiver_wallet_tx (user_id, tx_type, amount, note, ref, created_at) "
            "VALUES (?, 'withdraw_hold', ?, ?, ?, ?)",
            (uid, -amt, f"Withdrawal requested ({method})", ref, now_iso),
        )
        c.commit()
        row = c.execute("SELECT * FROM receiver_withdrawals WHERE id = ?", (ins.lastrowid,)).fetchone()
        return True, dict(row), ""


def list_user_withdrawals(user_id: int, limit: int = 10) -> list[dict[str, Any]]:
    with db._LOCK:
        rows = db._conn().execute(
            "SELECT * FROM receiver_withdrawals WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (int(user_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]


def get_withdrawal(wd_id: int) -> Optional[dict[str, Any]]:
    with db._LOCK:
        row = db._conn().execute(
            "SELECT * FROM receiver_withdrawals WHERE id = ?",
            (int(wd_id),),
        ).fetchone()
        return dict(row) if row else None


def list_pending_withdrawals(limit: int = 20) -> list[dict[str, Any]]:
    with db._LOCK:
        rows = db._conn().execute(
            "SELECT * FROM receiver_withdrawals WHERE status = 'pending' ORDER BY id ASC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]


def review_withdrawal(wd_id: int, paid: bool, admin_id: int, note: str = "") -> Optional[dict[str, Any]]:
    """Mark pending withdrawal paid or reject & atomically refund shared users.balance."""
    with db._LOCK:
        c = db._conn()
        row = c.execute("SELECT * FROM receiver_withdrawals WHERE id = ?", (int(wd_id),)).fetchone()
        if not row or row["status"] != "pending":
            return None
        new_status = "paid" if paid else "rejected"
        now_iso = db.utcnow_iso()
        amt = round(float(row["amount"]), 2)
        cur = c.execute(
            "UPDATE receiver_withdrawals SET status = ?, admin_note = ?, reviewed_at = ?, reviewed_by = ? "
            "WHERE id = ? AND status = 'pending'",
            (new_status, str(note or "")[:120], now_iso, int(admin_id), int(wd_id)),
        )
        if cur.rowcount == 0:
            return None
        if not paid:
            c.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE user_id = ?",
                (amt, int(row["user_id"])),
            )
            c.execute(
                "INSERT INTO receiver_wallet_tx (user_id, tx_type, amount, note, ref, created_at) "
                "VALUES (?, 'refund', ?, ?, ?, ?)",
                (int(row["user_id"]), amt, "Withdrawal rejected & refunded", row["ref"], now_iso),
            )
        c.commit()
        return dict(c.execute("SELECT * FROM receiver_withdrawals WHERE id = ?", (int(wd_id),)).fetchone())


# ==================== Ledger & Stats ====================

def list_wallet_tx(user_id: int, limit: int = 8) -> list[dict[str, Any]]:
    with db._LOCK:
        rows = db._conn().execute(
            "SELECT * FROM receiver_wallet_tx WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (int(user_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]


def get_user_receiver_totals(user_id: int) -> dict[str, Any]:
    uid = int(user_id)
    with db._LOCK:
        c = db._conn()
        earned = float(
            c.execute(
                "SELECT COALESCE(SUM(quoted_rate), 0) FROM receiver_listings "
                "WHERE user_id = ? AND status = 'approved'",
                (uid,),
            ).fetchone()[0]
        )
        withdrawn = float(
            c.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM receiver_withdrawals "
                "WHERE user_id = ? AND status = 'paid'",
                (uid,),
            ).fetchone()[0]
        )
        pending_l = int(
            c.execute(
                "SELECT COUNT(*) FROM receiver_listings WHERE user_id = ? AND status IN ('pending', 'reviewing')",
                (uid,),
            ).fetchone()[0]
        )
        pending_w = int(
            c.execute(
                "SELECT COUNT(*) FROM receiver_withdrawals WHERE user_id = ? AND status = 'pending'",
                (uid,),
            ).fetchone()[0]
        )
        return {
            "earned": round(earned, 2),
            "withdrawn": round(withdrawn, 2),
            "pending_listings": pending_l,
            "pending_withdrawals": pending_w,
        }


def get_receiver_stats() -> dict[str, Any]:
    with db._LOCK:
        c = db._conn()
        return {
            "pending_listings": int(
                c.execute("SELECT COUNT(*) FROM receiver_listings WHERE status IN ('pending', 'reviewing')").fetchone()[0]
            ),
            "approved_listings": int(
                c.execute("SELECT COUNT(*) FROM receiver_listings WHERE status = 'approved'").fetchone()[0]
            ),
            "pending_withdrawals": int(
                c.execute("SELECT COUNT(*) FROM receiver_withdrawals WHERE status = 'pending'").fetchone()[0]
            ),
            "total_paid": float(
                c.execute(
                    "SELECT COALESCE(SUM(amount), 0) FROM receiver_withdrawals WHERE status = 'paid'"
                ).fetchone()[0]
            ),
            "active_rates": int(
                c.execute("SELECT COUNT(*) FROM receiver_rates WHERE active = 1").fetchone()[0]
            ),
        }
