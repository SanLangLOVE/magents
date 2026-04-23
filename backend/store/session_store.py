from __future__ import annotations

from dataclasses import dataclass, field
from threading import RLock


@dataclass
class SessionState:
    # idle | awaiting_order_id | awaiting_rebook_order_id | awaiting_rebook_details
    flow: str = "idle"
    data: dict = field(default_factory=dict)


class SessionStore:
    def __init__(self) -> None:
        self._lock = RLock()
        self._sessions: dict[str, SessionState] = {}

    def get(self, session_id: str) -> SessionState:
        with self._lock:
            st = self._sessions.get(session_id)
            if st is None:
                st = SessionState()
                self._sessions[session_id] = st
            return st

    def snapshot(self, session_id: str) -> dict:
        st = self.get(session_id)
        return {"flow": st.flow, "data": dict(st.data)}

