from __future__ import annotations

import time

import httpx


def _iter_sse_lines(resp: httpx.Response, max_lines: int = 200) -> list[str]:
    lines: list[str] = []
    for i, line in enumerate(resp.iter_lines()):
        if i >= max_lines:
            break
        if line is None:
            continue
        s = line.decode("utf-8", errors="ignore") if isinstance(line, (bytes, bytearray)) else str(line)
        lines.append(s.rstrip("\n"))
    return lines


def test_stream_emits_status_quickly(base_url: str) -> None:
    url = f"{base_url}/api/chat/stream"
    params = {"session_id": "t_stream_1", "message": "你好"}

    t0 = time.time()
    with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        with client.stream("GET", url, params=params) as resp:
            assert resp.status_code == 200
            # Read enough lines to catch keep-alive + status quickly.
            lines = _iter_sse_lines(resp, max_lines=20)

    assert time.time() - t0 < 10.0
    joined = "\n".join(lines)
    assert "event: status" in joined


def test_stream_ends_with_done(base_url: str) -> None:
    url = f"{base_url}/api/chat/stream"
    params = {"session_id": "t_stream_2", "message": "今天科技新闻"}

    with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        with client.stream("GET", url, params=params) as resp:
            assert resp.status_code == 200
            lines = _iter_sse_lines(resp, max_lines=200)

    # Some streams can be long; we assert that a done event appeared.
    joined = "\n".join(lines)
    assert "event: done" in joined

