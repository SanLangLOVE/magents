from __future__ import annotations

import time

import httpx


def test_rebook_flow_creates_new_order(base_url: str) -> None:
    sid = f"t_rebook_{int(time.time())}"

    # First refund an existing paid order so it becomes eligible for rebook.
    r1 = httpx.post(
        f"{base_url}/api/chat",
        json={"session_id": sid, "message": "我要退票 B67890"},
        timeout=10.0,
    )
    assert r1.status_code == 200
    assert r1.json()["agent"] == "refund"

    # Start rebooking.
    r2 = httpx.post(
        f"{base_url}/api/chat",
        json={"session_id": sid, "message": "重新预定 B67890"},
        timeout=10.0,
    )
    assert r2.status_code == 200
    j2 = r2.json()
    assert j2["agent"] == "rebook"
    assert "补充" in j2["reply"] or "关键信息" in j2["reply"]

    # Provide details and expect a new order id.
    r3 = httpx.post(
        f"{base_url}/api/chat",
        json={"session_id": sid, "message": "4月30日 张三 苏州→上海 二等座"},
        timeout=10.0,
    )
    assert r3.status_code == 200
    j3 = r3.json()
    assert j3["agent"] == "rebook"
    assert "新订单号" in j3["reply"]

