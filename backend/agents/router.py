from __future__ import annotations

import re

from backend.agents.chat import ChatAgent
from backend.agents.news import NewsAgent
from backend.agents.orders import OrdersAgent
from backend.agents.refund import RefundAgent
from backend.agents.rebook import RebookAgent
from backend.agents.weather import WeatherAgent
from backend.db.database import Database
from backend.store.session_store import SessionStore


_WEATHER_HINTS = ("天气", "温度", "下雨", "晴", "风", "冷不冷", "热不热")
_NEWS_HINTS = ("新闻", "热点", "头条", "今天发生什么", "最新消息")
_REFUND_HINTS = ("退票", "退款", "取消订单", "改签", "退掉", "退单")
_REBOOK_HINTS = ("重新预定", "重新预订", "重新订", "再订", "再预定", "重订", "重新下单")
_ORDER_ID_RE = re.compile(r"\b[A-Z]\d{5,}\b")
_REFUND_CANCEL_HINTS = ("取消", "退出", "不退了", "算了", "不用了", "停止")
_ORDERS_HINTS = ("我的订单", "有哪些订单", "我有那些订单", "订单列表", "查订单", "查询订单")
_WEATHER_FOLLOWUP_HINTS = (
    "适合",
    "能不能",
    "可以吗",
    "要不要",
    "穿什么",
    "带伞",
    "需要带伞",
    "会不会下雨",
    "冷吗",
    "热吗",
    "风大吗",
)
_WEATHER_REPLY_CITY_RE = re.compile(r"^([\u4e00-\u9fff]{2,10})：")


class RouterAgent:
    name = "router"

    def __init__(self, *, store: SessionStore, db: Database) -> None:
        self.store = store
        self.db = db
        self.weather_agent = WeatherAgent()
        self.news_agent = NewsAgent()
        self.refund_agent = RefundAgent(store=store, db=db)
        self.rebook_agent = RebookAgent(store=store, db=db)
        self.chat_agent = ChatAgent()
        self.orders_agent = OrdersAgent(db=db)

    def handle(self, session_id: str, message: str) -> dict:
        st = self.store.get(session_id)
        msg = (message or "").strip()

        # Derive last-turn context from DB (robust across restarts) and merge into SessionStore.
        last_agent_db = ""
        last_city_db = ""
        try:
            msgs = self.db.list_messages(session_id=session_id, limit=200)
            for m in reversed(msgs):
                if (m.get("role") or "") != "assistant":
                    continue
                last_agent_db = (m.get("agent") or "").strip()
                if last_agent_db == "weather":
                    mm = _WEATHER_REPLY_CITY_RE.search(str(m.get("content") or "").strip())
                    if mm:
                        last_city_db = mm.group(1)
                break
        except Exception:
            last_agent_db = ""
            last_city_db = ""

        # Keep a best-effort memory in SessionStore too.
        if last_agent_db and not st.data.get("last_agent"):
            st.data["last_agent"] = last_agent_db
        if last_city_db and not st.data.get("last_city"):
            st.data["last_city"] = last_city_db

        # If user is mid rebook flow, keep them in it.
        if st.flow in {"awaiting_rebook_order_id", "awaiting_rebook_details"}:
            return self.rebook_agent.handle(session_id=session_id, message=msg)

        if st.flow == "awaiting_order_id":
            # Allow user to cancel the refund flow, or switch intent without being stuck.
            if any(h in msg for h in _REFUND_CANCEL_HINTS):
                st.flow = "idle"
                st.data.pop("order_id", None)
            else:
                # If user didn't provide an order id, we allow switching to other intents.
                if not _ORDER_ID_RE.search(msg) and not self._looks_like_refund(msg):
                    st.flow = "idle"
                    st.data.pop("order_id", None)
                else:
                    return self.refund_agent.handle(session_id=session_id, message=msg)

        # refund flow may have been cleared above; continue normal routing.

        # If still awaiting (rare), honor it.
        if st.flow == "awaiting_order_id":
            return self.refund_agent.handle(session_id=session_id, message=msg)

        if self._looks_like_refund(msg):
            return self.refund_agent.handle(session_id=session_id, message=msg)

        if self._looks_like_rebook(msg):
            return self.rebook_agent.handle(session_id=session_id, message=msg)

        if self._looks_like_weather(msg):
            return self.weather_agent.handle(msg)

        if self._looks_like_news(msg):
            return self.news_agent.handle(msg)

        if self._looks_like_orders(msg):
            return self.orders_agent.handle()

        if _ORDER_ID_RE.search(msg):
            # 用户只发了订单号：引导其走退票流程（更符合直觉）
            return self.refund_agent.handle(session_id=session_id, message=msg)

        # Follow-up heuristic: if last turn was weather and user asks an implicit suitability question,
        # keep routing to weather using the remembered city.
        last_agent = str(st.data.get("last_agent") or last_agent_db or "")
        last_city = str(st.data.get("last_city") or last_city_db or "").strip()
        if last_agent == "weather" and self._looks_like_weather_followup(msg):
            prefix = f"{last_city}天气".strip() if last_city else "天气"
            return self.weather_agent.handle(f"{prefix} {msg}".strip())

        # 兜底：其它问题走通用聊天
        return self.chat_agent.handle(msg)

    @staticmethod
    def _looks_like_weather(text: str) -> bool:
        return any(h in text for h in _WEATHER_HINTS)

    @staticmethod
    def _looks_like_news(text: str) -> bool:
        return any(h in text for h in _NEWS_HINTS)

    @staticmethod
    def _looks_like_refund(text: str) -> bool:
        return any(h in text for h in _REFUND_HINTS)

    @staticmethod
    def _looks_like_rebook(text: str) -> bool:
        return any(h in text for h in _REBOOK_HINTS)

    @staticmethod
    def _looks_like_orders(text: str) -> bool:
        return any(h in text for h in _ORDERS_HINTS) or ("订单" in text and "退票" not in text and "退款" not in text)

    @staticmethod
    def _looks_like_weather_followup(text: str) -> bool:
        t = (text or "").strip()
        if not t:
            return False
        # If user already explicitly asked weather/news/refund/orders/rebook, don't treat as follow-up.
        if RouterAgent._looks_like_weather(t) or RouterAgent._looks_like_news(t) or RouterAgent._looks_like_refund(t) or RouterAgent._looks_like_rebook(t) or RouterAgent._looks_like_orders(t):
            return False
        return any(h in t for h in _WEATHER_FOLLOWUP_HINTS)

