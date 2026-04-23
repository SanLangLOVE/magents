from __future__ import annotations

from backend.db.database import Database


class OrdersAgent:
    name = "orders"

    def __init__(self, *, db: Database) -> None:
        self.db = db

    def handle(self) -> dict:
        orders = self.db.list_orders(limit=20)
        if not orders:
            return {
                "reply": "当前没有订单记录（SQLite orders 表为空）。",
                "agent": self.name,
                "state": None,
            }

        lines = ["你的订单详情（来自 SQLite）："]
        for i, o in enumerate(orders[:20], start=1):
            lines.append("")
            lines.append(f"{i}. 订单号：{o.order_id}")
            lines.append(f"   商品：{o.item}")
            lines.append(f"   金额：¥{o.price_cents/100:.2f}")
            lines.append(f"   状态：{o.status}")
            lines.append(f"   创建时间：{o.created_at}")

            refunds = self.db.list_refunds(o.order_id, limit=20)
            if refunds:
                lines.append(f"   退票记录：{len(refunds)} 条")
                for j, r in enumerate(refunds[:5], start=1):
                    reason = r.get("reason") or "-"
                    lines.append(
                        "   - #{n} {ts} | {result} | 原因：{reason} | {msg}".format(
                            n=j,
                            ts=r.get("created_at") or "-",
                            result=r.get("result") or "-",
                            reason=reason,
                            msg=r.get("message") or "-",
                        )
                    )
                if len(refunds) > 5:
                    lines.append(f"   - … 还有 {len(refunds) - 5} 条记录未展示")
            else:
                lines.append("   退票记录：无")

        lines.append("")
        lines.append("可用操作：")
        lines.append("- 对 `paid` 订单：说“我要退票 A12345”")
        lines.append("- 对 `refunded` 订单：说“重新预定 A12345”（我会继续问你补充日期/乘客等信息）")
        return {"reply": "\n".join(lines), "agent": self.name, "state": None}

