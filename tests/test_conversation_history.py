from __future__ import annotations

import httpx


def test_conversation_history_persists_messages(base_url: str) -> None:
    sid = "t_hist_1"

    r = httpx.post(
        f"{base_url}/api/chat",
        json={"session_id": sid, "message": "北京天气怎么样"},
        timeout=20.0,
    )
    assert r.status_code == 200

    r2 = httpx.get(f"{base_url}/api/conversations", timeout=10.0)
    assert r2.status_code == 200
    items = (r2.json().get("items") or [])
    assert any(it.get("session_id") == sid for it in items)

    r3 = httpx.get(f"{base_url}/api/conversations/{sid}", timeout=10.0)
    assert r3.status_code == 200
    msgs = r3.json().get("messages") or []
    # user + assistant at least
    roles = [m.get("role") for m in msgs]
    assert "user" in roles
    assert "assistant" in roles


def test_conversation_summary_endpoint(base_url: str) -> None:
    sid = "t_hist_sum_1"
    httpx.post(
        f"{base_url}/api/chat",
        json={"session_id": sid, "message": "我要退票 B67890"},
        timeout=20.0,
    )
    r = httpx.post(f"{base_url}/api/conversations/{sid}/summary", timeout=20.0)
    assert r.status_code == 200
    j = r.json()
    assert j.get("session_id") == sid
    assert isinstance(j.get("summary"), str)
    assert j["summary"].strip()

    r2 = httpx.get(f"{base_url}/api/conversations/{sid}", timeout=10.0)
    msgs = r2.json().get("messages") or []
    assert any((m.get("agent") == "summary") for m in msgs)

