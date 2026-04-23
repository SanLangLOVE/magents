from __future__ import annotations

import re


_ORDER_ID_RE = re.compile(r"\b([A-Z]\d{5,}|N\d{5,})\b")


def summarize_messages(messages: list[dict]) -> str:
    """
    Deterministic fallback summary for a conversation.
    messages: rows from Database.list_messages (role/content/agent/created_at).
    """
    user_msgs = [m for m in messages if (m.get("role") or "") == "user"]
    assistant_msgs = [m for m in messages if (m.get("role") or "") == "assistant"]

    if not messages:
        return "该会话暂无可总结内容。"

    first_user = (user_msgs[0].get("content") if user_msgs else "") or ""
    first_user = first_user.strip().splitlines()[0] if first_user.strip() else ""

    order_ids: list[str] = []
    for m in messages:
        for oid in _ORDER_ID_RE.findall(str(m.get("content") or "")):
            if oid not in order_ids:
                order_ids.append(oid)

    new_orders = [x for x in order_ids if x.startswith("N")]
    old_orders = [x for x in order_ids if not x.startswith("N")]

    agents = []
    for m in assistant_msgs:
        a = (m.get("agent") or "").strip()
        if a and a not in agents:
            agents.append(a)

    lines: list[str] = []
    lines.append("## 历史会话总结")
    if first_user:
        lines.append(f"- 用户起始诉求：{first_user}")
    if agents:
        lines.append(f"- 涉及模块：{', '.join(agents)}")
    if old_orders:
        lines.append(f"- 相关订单号：{', '.join(old_orders)}")
    if new_orders:
        lines.append(f"- 新生成订单：{', '.join(new_orders)}")

    # Add a brief outcome hint based on last assistant message
    last_assistant = (assistant_msgs[-1].get("content") if assistant_msgs else "") or ""
    last_assistant_line = last_assistant.strip().splitlines()[0] if last_assistant.strip() else ""
    if last_assistant_line:
        lines.append(f"- 最终结果：{last_assistant_line[:60]}")

    return "\n".join(lines).strip() + "\n"

