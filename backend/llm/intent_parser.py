from __future__ import annotations

import json
import re

import httpx

from backend.llm.zhipu_client import ZhipuClient


_JSON_OBJ_RE = re.compile(r"\{[\s\S]*\}")

ALLOWED_INTENTS = {"weather", "news", "refund", "orders", "rebook", "chat"}


def _extract_json_object(text: str) -> dict | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except Exception:
        pass

    m = _JSON_OBJ_RE.search(text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def parse_intent_with_llm(*, zhipu: ZhipuClient, message: str) -> dict | None:
    system = (
        "你是一个意图解析器，只输出严格 JSON（不要输出任何其它文本）。\n"
        "根据用户输入，返回如下 JSON：\n"
        "{\n"
        '  "intent": "weather|news|refund|orders|rebook|chat",\n'
        '  "city": "城市名或空",\n'
        '  "news_keyword": "关键词或空",\n'
        '  "order_id": "订单号如A12345或空",\n'
        '  "cancel_refund": true|false\n'
        "}\n"
        "规则：\n"
        "- 天气：用户问某地天气/温度/适合出行 => intent=weather，city=提取的城市名\n"
        "- 新闻：用户问新闻/热点/头条/某主题新闻 => intent=news，news_keyword=主题或关键词\n"
        "- 退票：用户说退票/退款/取消订单/改签 => intent=refund；若用户表达取消退票流程则 cancel_refund=true\n"
        "- 订单：用户问我的订单/订单列表/有哪些订单 => intent=orders\n"
        "- 重新预定：用户说重新预定/再订/重新下单/重订 => intent=rebook，order_id=原订单号（如有）\n"
        "- 其它 => intent=chat\n"
    )
    user = message.strip()
    try:
        # Do not impose a client-side timeout here: we want semantic-first routing
        # to complete rather than forcing a fallback that can mis-route.
        # Still keep a finite timeout to avoid hanging the whole UX.
        out = zhipu.complete(system=system, user=user, timeout_s=15.0)
    except httpx.HTTPError:
        # Includes transport errors and non-2xx HTTP (e.g. 401/429).
        # Callers should safely fall back to rule-based routing.
        return None

    obj = _extract_json_object(out)
    if not obj:
        return None

    intent = str(obj.get("intent") or "").strip()
    if intent not in ALLOWED_INTENTS:
        return None

    def norm_str(v: object) -> str | None:
        s = str(v).strip() if v is not None else ""
        return s if s and s.lower() not in {"null", "none"} else None

    return {
        "intent": intent,
        "city": norm_str(obj.get("city")),
        "news_keyword": norm_str(obj.get("news_keyword")),
        "order_id": norm_str(obj.get("order_id")),
        "cancel_refund": bool(obj.get("cancel_refund") or False),
    }

