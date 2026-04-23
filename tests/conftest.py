from __future__ import annotations

import os
import sys
import socket
import subprocess
import time
from dataclasses import dataclass

import httpx
import pytest


# Ensure repo root is on sys.path for direct imports like `import backend...`
_ROOT = os.path.abspath(os.getcwd())
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_health(base_url: str, timeout_s: float = 15.0) -> None:
    deadline = time.time() + timeout_s
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base_url}/api/health", timeout=2.0)
            if r.status_code == 200:
                return
        except Exception as e:  # noqa: BLE001
            last_err = e
        time.sleep(0.2)
    raise RuntimeError(f"Server not healthy at {base_url}. Last error: {last_err}")


@dataclass
class ServerHandle:
    base_url: str
    proc: subprocess.Popen[str] | None


@pytest.fixture(scope="session")
def server() -> ServerHandle:
    """
    Two modes:
    - If BASE_URL is set: use existing server (no process management).
    - Else: start uvicorn on a random port and stop it after tests.
    """
    base_url = os.getenv("BASE_URL")
    if base_url:
        _wait_health(base_url)
        return ServerHandle(base_url=base_url.rstrip("/"), proc=None)

    port = _pick_free_port()
    base_url = f"http://127.0.0.1:{port}"

    env = os.environ.copy()
    # Ensure we don't accidentally rely on user terminal encoding.
    env.setdefault("PYTHONIOENCODING", "utf-8")

    cmd = [
        "python",
        "-m",
        "uvicorn",
        "backend.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]
    proc = subprocess.Popen(  # noqa: S603
        cmd,
        env=env,
        cwd=os.getcwd(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        _wait_health(base_url)
        yield ServerHandle(base_url=base_url, proc=proc)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture
def base_url(server: ServerHandle) -> str:
    return server.base_url

