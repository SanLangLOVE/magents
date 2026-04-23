from __future__ import annotations

import re

from backend.tools.news_tool import NewsFetchError, get_news


_TOPIC_RE = re.compile(r"(科技|财经|体育|社会|娱乐)")
_KEYWORD_AFTER_NEWS_RE = re.compile(r"(?:查询|看看|帮我找|给我|来点)?(.{0,20})新闻")


class NewsAgent:
    name = "news"

    def handle(self, message: str) -> dict:
        msg = (message or "").strip()
        m = _TOPIC_RE.search(msg)
        topic = m.group(1) if m else None
        if topic is None:
            km = _KEYWORD_AFTER_NEWS_RE.search(msg)
            if km:
                kw = (km.group(1) or "").strip()
                # Filter out overly generic prefixes
                kw = kw.replace("的", "").strip()
                topic = kw or None

        try:
            items = get_news(topic=topic, limit=5)
            lines = ["给你 5 条新闻（RSS，含来源链接）："]
            for i, n in enumerate(items, start=1):
                link = n.get("link")
                if link:
                    lines.append(f"{i}. [{n['topic']}] {n['title']}（{n['source']}）\n   {link}")
                else:
                    lines.append(f"{i}. [{n['topic']}] {n['title']}（{n['source']}）")
            if topic and all(topic not in (it.get("title") or "") for it in items):
                lines.append(f"\n注：未在标题中匹配到关键词“{topic}”，已返回最新条目。")
            return {"reply": "\n".join(lines), "agent": self.name, "state": None}
        except NewsFetchError as e:
            return {"reply": f"新闻查询失败：{e}", "agent": self.name, "state": None}

