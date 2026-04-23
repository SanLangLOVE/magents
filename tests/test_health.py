def test_health_ok(base_url: str) -> None:
    import httpx

    r = httpx.get(f"{base_url}/api/health", timeout=5.0)
    assert r.status_code == 200
    assert r.json().get("ok") is True

