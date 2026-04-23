from __future__ import annotations

import json
import os
from typing import Iterable

import httpx


ZHIPU_CHAT_URL = "https://open.bigmodel.cn/api/paas/v4/chat/completions"


class ZhipuClient:
    def __init__(self, api_key: str, *, model: str = "glm-4.7") -> None:
        self.api_key = api_key
        self.model = model

    @classmethod
    def from_env(cls) -> "ZhipuClient | None":
        # Support multiple env var names for local dev convenience.
        # Preferred: ZHIPU_API_KEY (consistent with README/.env.example).
        # Back-compat: AUTH_TOKEN / ZHIPU_AUTH_TOKEN (users may copy from docs).
        key = (
            os.getenv("ZHIPU_API_KEY")
            or os.getenv("ZHIPU_AUTH_TOKEN")
            or os.getenv("AUTH_TOKEN")
            or os.getenv("auth_token")
        )
        key = (key or "").strip().strip('"').strip("'")
        if not key or key.lower() in {"your_key_here", "your-key-here"}:
            return None
        model = os.getenv("ZHIPU_MODEL", "glm-4.7")
        return cls(api_key=key, model=model)

    def stream_chat(self, *, system: str, user: str, timeout_s: float | None = 90.0) -> Iterable[str]:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {
            "model": self.model,
            "stream": True,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }

        # Use explicit UTF-8 decoding for streaming lines.
        timeout = httpx.Timeout(None) if timeout_s is None else httpx.Timeout(timeout_s, connect=10.0)
        with httpx.Client(timeout=timeout) as client:
            with client.stream("POST", ZHIPU_CHAT_URL, headers=headers, json=payload) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line:
                        continue
                    if isinstance(line, bytes):
                        line = line.decode("utf-8", errors="replace")
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue

                    data = line[len("data:") :].strip()
                    if data == "[DONE]":
                        return

                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        continue

                    # OpenAI-compatible shape: choices[0].delta.content
                    try:
                        delta = obj["choices"][0].get("delta") or {}
                        content = delta.get("content")
                        if content:
                            yield str(content)
                            continue
                    except Exception:
                        pass

                    # Fallback shape: choices[0].message.content
                    try:
                        msg = obj["choices"][0].get("message") or {}
                        content = msg.get("content")
                        if content:
                            yield str(content)
                    except Exception:
                        continue

    def complete(self, *, system: str, user: str, timeout_s: float | None = 30.0) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        timeout = httpx.Timeout(None) if timeout_s is None else httpx.Timeout(timeout_s, connect=10.0)
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(ZHIPU_CHAT_URL, headers=headers, json=payload)
            resp.raise_for_status()
            obj = resp.json()
            # OpenAI-like: choices[0].message.content
            try:
                return str(obj["choices"][0]["message"]["content"])
            except Exception:
                # Fallback: try delta/message variants
                try:
                    return str(obj["choices"][0].get("delta", {}).get("content") or "")
                except Exception:
                    return ""

