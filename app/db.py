
import logging
import sqlite3
from pathlib import Path

logger = logging.getLogger("expense_tracker.db")

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "expenses.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    amount REAL,
    merchant TEXT,
    category TEXT NOT NULL,
    raw_text TEXT,
    confidence REAL NOT NULL DEFAULT 0,
    image_path TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(category);
CREATE INDEX IF NOT EXISTS idx_expenses_created_at ON expenses(created_at);
"""


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    conn = _connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
        logger.info("event=db_initialized path=%s", DB_PATH)
    finally:
        conn.close()


def health_check() -> str:
    try:
        conn = _connect()
        conn.execute("SELECT 1")
        conn.close()
        return "ok"
    except Exception as exc:
        logger.error("event=db_health_check_failed error=%s", exc)
        return f"error: {exc}"


def insert_expense(*, amount: float | None, merchant: str | None, category: str,
                    raw_text: str, confidence: float, image_path: str) -> int:
    conn = _connect()
    try:
        cursor = conn.execute(
            """INSERT INTO expenses (amount, merchant, category, raw_text, confidence, image_path)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (amount, merchant, category, raw_text, confidence, image_path),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def list_expenses(limit: int = 100) -> list[dict]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM expenses ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def category_summary() -> list[dict]:
    conn = _connect()
    try:
        rows = conn.execute(
            """SELECT category, COUNT(*) as count, COALESCE(SUM(amount), 0) as total
               FROM expenses GROUP BY category ORDER BY total DESC"""
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def update_expense(expense_id: int, *, amount: float | None = None,
                    merchant: str | None = None, category: str | None = None) -> dict | None:
    conn = _connect()
    try:
        existing = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        if not existing:
            return None

        new_amount = amount if amount is not None else existing["amount"]
        new_merchant = merchant if merchant is not None else existing["merchant"]
        new_category = category if category is not None else existing["category"]

        conn.execute(
            "UPDATE expenses SET amount = ?, merchant = ?, category = ?, confidence = 1.0 WHERE id = ?",
            (new_amount, new_merchant, new_category, expense_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        return dict(row)
    finally:
        conn.close()


def delete_expense(expense_id: int) -> bool:
    conn = _connect()
    try:
        cursor = conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()
