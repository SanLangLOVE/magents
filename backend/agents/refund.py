from __future__ import annotations

import re

from backend.db.database import Database
from backend.store.session_store import SessionStore


_ORDER_ID_RE = re.compile(r"\b([A-Z]\d{5,})\b")


class RefundAgent:
    name = "refund"

    def __init__(self, *, store: SessionStore, db: Database) -> None:
        self.store = store
        self.db = db

    def handle(self, session_id: str, message: str) -> dict:
        st = self.store.get(session_id)
        msg = (message or "").strip()

        order_id = self._extract_order_id(msg) or st.data.get("order_id")
        if not order_id:
            st.flow = "awaiting_order_id"
            st.data.pop("order_id", None)
            return {
                "reply": "好的，请提供你的订单号（示例：A12345）。",
                "agent": self.name,
                "state": self.store.snapshot(session_id),
            }

        st.data["order_id"] = order_id
        order = self.db.get_order(order_id)
        if not order:
            st.flow = "awaiting_order_id"
            return {
                "reply": f"我没找到订单号 `{order_id}`。请再确认一次，或换个订单号（例如 A12345）。",
                "agent": self.name,
                "state": self.store.snapshot(session_id),
            }

        if order.status == "refunded":
            st.flow = "idle"
            st.data.pop("order_id", None)
            self.db.create_refund(
                order_id=order_id,
                reason=None,
                result="fail",
                message="订单已退票，无法重复退票",
            )
            return {
                "reply": (
                    f"订单 `{order_id}` 已经是退票状态，无法重复退票。\n"
                    "如果你想重新出行/入住，可以说：`重新预定 {order_id}`，我会引导你补充信息。"
                ).format(order_id=order_id),
                "agent": self.name,
                "state": self.store.snapshot(session_id),
            }

        st.flow = "idle"
        st.data.pop("order_id", None)
        self.db.mark_refunded(order_id)
        self.db.create_refund(
            order_id=order_id,
            reason=None,
            result="success",
            message="退票成功，预计 1-3 个工作日原路退回",
        )
        reply = (
            f"已为你提交退票申请。\n"
            f"- 订单号：{order_id}\n"
            f"- 商品：{order.item}\n"
            f"- 金额：{order.price_cents/100:.2f} 元\n"
            f"- 结果：退票成功，预计 1-3 个工作日原路退回"
        )
        return {"reply": reply, "agent": self.name, "state": self.store.snapshot(session_id)}

    @staticmethod
    def _extract_order_id(text: str) -> str | None:
        m = _ORDER_ID_RE.search(text or "")
        return m.group(1) if m else None

