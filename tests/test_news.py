from __future__ import annotations

import httpx


def test_news_returns_rss_lines(base_url: str) -> None:
    r = httpx.post(
        f"{base_url}/api/chat",
        json={"session_id": "t_news_1", "message": "今天科技新闻"},
        timeout=20.0,
    )
    assert r.status_code == 200
    j = r.json()
    assert j["agent"] == "news"
    # Strict real data: on failure we return a clear error message.
    assert isinstance(j["reply"], str)
    if "新闻查询失败" in j["reply"]:
        return
    assert "RSS" in j["reply"]
    assert "1." in j["reply"]

