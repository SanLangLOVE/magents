from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
import time


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Order:
    order_id: str
    item: str
    price_cents: int
    status: str
    created_at: str


@dataclass(frozen=True)
class Conversation:
    session_id: str
    title: str
    created_at: str
    updated_at: str


class Database:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._lock = RLock()

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_if_empty()

    @classmethod
    def from_env(cls) -> "Database":
        db_path = os.getenv("SQLITE_PATH", "./data/app.db")
        return cls(db_path=db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS orders (
                  order_id TEXT PRIMARY KEY,
                  item TEXT NOT NULL,
                  price_cents INTEGER NOT NULL,
                  status TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS refunds (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  order_id TEXT NOT NULL,
                  reason TEXT NULL,
                  result TEXT NOT NULL,
                  message TEXT NOT NULL,
                  created_at TEXT NOT NULL,
                  FOREIGN KEY(order_id) REFERENCES orders(order_id)
                );

                CREATE TABLE IF NOT EXISTS conversations (
                  session_id TEXT PRIMARY KEY,
                  title TEXT NOT NULL,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  summary TEXT NULL,
                  summary_updated_at TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  session_id TEXT NOT NULL,
                  role TEXT NOT NULL,          -- user|assistant|system
                  content TEXT NOT NULL,
                  agent TEXT NULL,
                  created_at TEXT NOT NULL,
                  FOREIGN KEY(session_id) REFERENCES conversations(session_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_session_id_created_at
                  ON messages(session_id, created_at);

                CREATE INDEX IF NOT EXISTS idx_conversations_updated_at
                  ON conversations(updated_at);
                """
            )

            # Safe migrations for existing DB files (SQLite doesn't support IF NOT EXISTS for columns).
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(conversations)").fetchall()}
            if "summary" not in cols:
                conn.execute("ALTER TABLE conversations ADD COLUMN summary TEXT NULL;")
            if "summary_updated_at" not in cols:
                conn.execute("ALTER TABLE conversations ADD COLUMN summary_updated_at TEXT NULL;")

    def _seed_if_empty(self) -> None:
        with self._lock, self._connect() as conn:
            cur = conn.execute("SELECT COUNT(1) AS c FROM orders")
            if int(cur.fetchone()["c"]) > 0:
                return
            now = _utc_now_iso()
            conn.executemany(
                "INSERT INTO orders(order_id,item,price_cents,status,created_at) VALUES (?,?,?,?,?)",
                [
                    ("A12345", "高铁票 G1234", 19900, "paid", now),
                    ("B67890", "机票 MU8888", 98000, "paid", now),
                    ("C24680", "酒店订单 H0001", 56000, "paid", now),
                ],
            )

    def get_order(self, order_id: str) -> Order | None:
        with self._lock, self._connect() as conn:
            cur = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,))
            row = cur.fetchone()
            if not row:
                return None
            return Order(
                order_id=row["order_id"],
                item=row["item"],
                price_cents=int(row["price_cents"]),
                status=row["status"],
                created_at=row["created_at"],
            )

    def list_orders(self, limit: int = 20) -> list[Order]:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            )
            rows = cur.fetchall()
            out: list[Order] = []
            for row in rows:
                out.append(
                    Order(
                        order_id=row["order_id"],
                        item=row["item"],
                        price_cents=int(row["price_cents"]),
                        status=row["status"],
                        created_at=row["created_at"],
                    )
                )
            return out

    def upsert_conversation(self, *, session_id: str, title: str | None = None) -> None:
        """
        Ensure a conversation row exists; update title if provided.
        """
        sid = (session_id or "").strip()
        if not sid:
            return
        now = _utc_now_iso()
        t = (title or "").strip()
        if not t:
            t = "新对话"
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO conversations(session_id,title,created_at,updated_at)
                VALUES (?,?,?,?)
                ON CONFLICT(session_id) DO UPDATE SET
                  updated_at=excluded.updated_at
                """,
                (sid, t, now, now),
            )
            if title is not None and title.strip():
                conn.execute("UPDATE conversations SET title=?, updated_at=? WHERE session_id=?", (t, now, sid))

    def touch_conversation(self, *, session_id: str) -> None:
        sid = (session_id or "").strip()
        if not sid:
            return
        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE conversations SET updated_at=? WHERE session_id=?", (now, sid))

    def add_message(
        self,
        *,
        session_id: str,
        role: str,
        content: str,
        agent: str | None = None,
    ) -> None:
        sid = (session_id or "").strip()
        if not sid:
            return
        role = (role or "").strip() or "user"
        content = (content or "").rstrip()
        if not content:
            return
        # Ensure conversation exists; if it's first user message, use it as title.
        title = None
        if role == "user":
            title = content.strip().splitlines()[0][:24]
        self.upsert_conversation(session_id=sid, title=title)
        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO messages(session_id,role,content,agent,created_at) VALUES (?,?,?,?,?)",
                (sid, role, content, agent, now),
            )
            conn.execute("UPDATE conversations SET updated_at=? WHERE session_id=?", (now, sid))

    def list_conversations(self, limit: int = 50) -> list[Conversation]:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "SELECT session_id,title,created_at,updated_at FROM conversations ORDER BY updated_at DESC LIMIT ?",
                (int(limit),),
            )
            rows = cur.fetchall()
            out: list[Conversation] = []
            for r in rows:
                out.append(
                    Conversation(
                        session_id=r["session_id"],
                        title=r["title"],
                        created_at=r["created_at"],
                        updated_at=r["updated_at"],
                    )
                )
            return out

    def set_conversation_summary(self, *, session_id: str, summary: str) -> None:
        sid = (session_id or "").strip()
        if not sid:
            return
        s = (summary or "").strip()
        if not s:
            return
        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE conversations SET summary=?, summary_updated_at=?, updated_at=? WHERE session_id=?", (s, now, now, sid))

    def get_conversation_summary(self, *, session_id: str) -> dict | None:
        sid = (session_id or "").strip()
        if not sid:
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT session_id, summary, summary_updated_at FROM conversations WHERE session_id=?",
                (sid,),
            ).fetchone()
            if not row:
                return None
            return {"session_id": row["session_id"], "summary": row["summary"], "summary_updated_at": row["summary_updated_at"]}

    def list_messages(self, session_id: str, limit: int = 500) -> list[dict]:
        sid = (session_id or "").strip()
        if not sid:
            return []
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                SELECT id, role, content, agent, created_at
                FROM messages
                WHERE session_id=?
                ORDER BY id ASC
                LIMIT ?
                """,
                (sid, int(limit)),
            )
            rows = cur.fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "role": r["role"],
                    "content": r["content"],
                    "agent": r["agent"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def mark_refunded(self, order_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE orders SET status = ? WHERE order_id = ?", ("refunded", order_id))

    def create_refund(
        self,
        *,
        order_id: str,
        reason: str | None,
        result: str,
        message: str,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO refunds(order_id,reason,result,message,created_at) VALUES (?,?,?,?,?)",
                (order_id, reason, result, message, _utc_now_iso()),
            )

    def list_refunds(self, order_id: str, limit: int = 50) -> list[dict]:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "SELECT order_id, reason, result, message, created_at FROM refunds WHERE order_id=? ORDER BY created_at DESC LIMIT ?",
                (order_id, int(limit)),
            )
            rows = cur.fetchall()
            out: list[dict] = []
            for r in rows:
                out.append(
                    {
                        "order_id": r["order_id"],
                        "reason": r["reason"],
                        "result": r["result"],
                        "message": r["message"],
                        "created_at": r["created_at"],
                    }
                )
            return out

    def create_order(
        self,
        *,
        item: str,
        price_cents: int,
        status: str = "paid",
        order_id: str | None = None,
    ) -> Order:
        """
        Create a new order row and return it.
        If order_id is not provided, generate a best-effort unique id.
        """
        if order_id is None:
            # Human-readable, deterministic-ish id for demo purposes.
            # Example: N12345 (5 digits) where digits are derived from time.
            suffix = int(time.time() * 1000) % 100000
            order_id = f"N{suffix:05d}"

        with self._lock, self._connect() as conn:
            created_at = _utc_now_iso()
            conn.execute(
                "INSERT INTO orders(order_id,item,price_cents,status,created_at) VALUES (?,?,?,?,?)",
                (order_id, item, int(price_cents), status, created_at),
            )
            return Order(
                order_id=order_id,
                item=item,
                price_cents=int(price_cents),
                status=status,
                created_at=created_at,
            )

