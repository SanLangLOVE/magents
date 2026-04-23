from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time

import httpx
import pytest


def test_start_script_can_start_on_port() -> None:
    """
    Smoke test: start.ps1 should start a server on a given port.
    We don't assert the kill path here; just that it can boot.
    """
    if platform.system() != "Windows":
        pytest.skip("start.ps1 is Windows-only")
    if shutil.which("powershell") is None:
        pytest.skip("powershell not found on PATH")

    port = 54321
    base_url = f"http://127.0.0.1:{port}"

    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")

    proc = subprocess.Popen(  # noqa: S603
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            f"cd '{os.getcwd()}'; ./scripts/start.ps1 -Port {port}",
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                r = httpx.get(f"{base_url}/api/health", timeout=2.0)
                if r.status_code == 200:
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.2)
        else:
            raise AssertionError("Server did not start via start.ps1")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

