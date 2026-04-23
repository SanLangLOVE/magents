from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import httpx


def test_refund_flow_writes_sqlite(base_url: str) -> None:
    # Use a fresh order to avoid interference.
    order_id = "C24680"
    sid = f"t_refund_{int(time.time())}"

    r1 = httpx.post(
        f"{base_url}/api/chat",
        json={"session_id": sid, "message": "我要退票"},
        timeout=10.0,
    )
    assert r1.status_code == 200
    j1 = r1.json()
    assert j1["agent"] == "refund"
    assert "订单号" in j1["reply"]

    r2 = httpx.post(
        f"{base_url}/api/chat",
        json={"session_id": sid, "message": order_id},
        timeout=10.0,
    )
    assert r2.status_code == 200
    j2 = r2.json()
    assert j2["agent"] == "refund"
    assert order_id in j2["reply"]

    # Verify DB side effects (default path).
    db_path = Path("data/app.db")
    assert db_path.exists()
    con = sqlite3.connect(db_path)
    try:
        status = con.execute("select status from orders where order_id=?", (order_id,)).fetchone()
        assert status is not None
        assert status[0] in ("refunded", "paid")
        refund_rows = con.execute("select count(1) from refunds where order_id=?", (order_id,)).fetchone()[0]
        assert refund_rows >= 1
    finally:
        con.close()

