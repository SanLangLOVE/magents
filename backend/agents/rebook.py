from __future__ import annotations

import re

from backend.db.database import Database
from backend.store.session_store import SessionStore


_ORDER_ID_RE = re.compile(r"\b([A-Z]\d{5,}|N\d{5,})\b")
_REBOOK_WORDS = {"重新预定", "重新预订", "重新订", "再订", "再预定", "重订", "重新下单"}


class RebookAgent:
    """
    Demo rebooking flow:
    - User provides a refunded order id
    - User provides rebooking details (date/passenger/etc.)
    - We create a new order in SQLite as a "paid" order
    """

    name = "rebook"

    def __init__(self, *, store: SessionStore, db: Database) -> None:
        self.store = store
        self.db = db

    def handle(self, session_id: str, message: str) -> dict:
        st = self.store.get(session_id)
        msg = (message or "").strip()

        order_id = self._extract_order_id(msg) or st.data.get("rebook_from_order_id")
        if not order_id:
            st.flow = "awaiting_rebook_order_id"
            st.data.pop("rebook_from_order_id", None)
            st.data.pop("rebook_details", None)
            return {
                "reply": "可以的。请提供要“重新预定”的原订单号（例如 A12345）。",
                "agent": self.name,
                "state": self.store.snapshot(session_id),
            }

        order = self.db.get_order(order_id)
        if not order:
            st.flow = "awaiting_rebook_order_id"
            st.data.pop("rebook_from_order_id", None)
            st.data.pop("rebook_details", None)
            return {
                "reply": f"我没找到订单号 `{order_id}`。请再确认一次，或换个订单号（例如 A12345）。",
                "agent": self.name,
                "state": self.store.snapshot(session_id),
            }

        if order.status != "refunded":
            st.flow = "idle"
            st.data.pop("rebook_from_order_id", None)
            st.data.pop("rebook_details", None)
            return {
                "reply": f"订单 `{order_id}` 当前状态是 `{order.status}`，不需要重新预定。若你要退票，请说“我要退票”。",
                "agent": self.name,
                "state": self.store.snapshot(session_id),
            }

        st.data["rebook_from_order_id"] = order_id

        # If user already provided details in the same message, use them.
        inline_details = self._strip_order_id(msg, order_id).strip()
        if inline_details in _REBOOK_WORDS:
            inline_details = ""
        details = inline_details or st.data.get("rebook_details")

        if not details:
            st.flow = "awaiting_rebook_details"
            return {
                "reply": (
                    "好的。为了重新预定，请补充关键信息（任意顺序即可）：\n"
                    "- 出行/入住日期（必填）\n"
                    "- 乘客/入住人姓名（必填）\n"
                    "- 其他需求：出发地/目的地、舱位/席别、房型、联系人手机号等（可选）\n\n"
                    "你可以直接回复一段话，比如：`4月30日 张三 苏州→上海 二等座`"
                ),
                "agent": self.name,
                "state": self.store.snapshot(session_id),
            }

        st.data["rebook_details"] = str(details).strip()

        # Create new order.
        new_item = f"重新预定（来自 {order_id}）| {order.item} | {st.data['rebook_details']}"
        created = self.db.create_order(item=new_item, price_cents=order.price_cents, status="paid")

        st.flow = "idle"
        st.data.pop("rebook_from_order_id", None)
        st.data.pop("rebook_details", None)

        reply = (
            "已为你创建新的预定订单（演示：写入 SQLite）。\n"
            f"- 新订单号：{created.order_id}\n"
            f"- 原订单号：{order_id}\n"
            f"- 商品：{order.item}\n"
            f"- 新预定信息：{details}\n"
            f"- 金额：¥{order.price_cents/100:.2f}\n"
            "- 状态：paid"
        )
        return {"reply": reply, "agent": self.name, "state": self.store.snapshot(session_id)}

    @staticmethod
    def _extract_order_id(text: str) -> str | None:
        m = _ORDER_ID_RE.search(text or "")
        return m.group(1) if m else None

    @staticmethod
    def _strip_order_id(text: str, order_id: str) -> str:
        # Remove the first occurrence of order_id to get inline details.
        return (text or "").replace(order_id, "", 1)

