from __future__ import annotations

import httpx


def test_weather_returns_realtime_or_error(base_url: str) -> None:
    r = httpx.post(
        f"{base_url}/api/chat",
        json={"session_id": "t_weather_1", "message": "北京天气怎么样"},
        timeout=20.0,
    )
    assert r.status_code == 200
    j = r.json()
    assert j["agent"] == "weather"
    assert isinstance(j["reply"], str)
    # Strict real data: either realtime or explicit failure.
    assert ("（实时" in j["reply"]) or ("天气查询失败" in j["reply"])


def test_weather_unsupported_city_errors(base_url: str) -> None:
    r = httpx.post(
        f"{base_url}/api/chat",
        json={"session_id": "t_weather_2", "message": "火星天气怎么样"},
        timeout=20.0,
    )
    assert r.status_code == 200
    j = r.json()
    assert j["agent"] == "weather"
    assert "天气查询失败" in j["reply"]

