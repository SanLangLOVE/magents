from __future__ import annotations


class ChatAgent:
    name = "chat"

    def handle(self, message: str) -> dict:
        # Main SSE handler will let the LLM answer directly.
        return {"reply": (message or "").strip(), "agent": self.name, "state": None}

