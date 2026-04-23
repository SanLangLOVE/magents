from __future__ import annotations

import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

_RSS_SOURCES = [
    # NOTE: RSS 源可能随时间变动；严格真实数据策略下，会自动尝试多个源，
    # 所有源都失败才报错（不降级到 mock）。
    {"name": "Solidot", "url": "https://www.solidot.org/index.rss"},
    {"name": "OSChina", "url": "https://www.oschina.net/news/rss"},
    {"name": "ifanr", "url": "https://www.ifanr.com/feed"},
    {"name": "V2EX_tech", "url": "https://www.v2ex.com/feed/tab/tech.xml"},
    {"name": "CoolShell", "url": "http://coolshell.cn/feed"},
    # People.cn has many category feeds; keep one as a backup.
    {"name": "People_politics", "url": "http://www.people.com.cn/rss/politics.xml"},
]


def _http_get(url: str, timeout_s: float = 8.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return resp.read()


def _parse_rss(xml_bytes: bytes, source_name: str) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    items: list[dict] = []

    # RSS 2.0: channel/item
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title:
            continue
        items.append({"topic": "RSS", "title": title, "source": source_name, "link": link or None})

    # Atom: entry/title
    if not items:
        ns_title = root.findall(".//{http://www.w3.org/2005/Atom}entry")
        for entry in ns_title:
            title = (entry.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
            if title:
                link_el = entry.find("{http://www.w3.org/2005/Atom}link")
                link = ""
                if link_el is not None:
                    link = (link_el.attrib.get("href") or "").strip()
                items.append({"topic": "RSS", "title": title, "source": source_name, "link": link or None})

    return items


def _fetch_rss_news(limit: int = 10) -> list[dict]:
    out: list[dict] = []
    for src in _RSS_SOURCES:
        # retry each source lightly to reduce transient flakiness
        last_ok = False
        for attempt in range(2):
            try:
                xml_bytes = _http_get(src["url"])
                out.extend(_parse_rss(xml_bytes, src["name"]))
                last_ok = True
                break
            except (urllib.error.URLError, TimeoutError, ET.ParseError):
                time.sleep(0.3 * (attempt + 1))
        if not last_ok:
            continue
        if len(out) >= limit:
            break
    return out[:limit]


class NewsFetchError(RuntimeError):
    pass


def get_news(topic: str | None = None, limit: int = 5) -> list[dict]:
    topic = (topic or "").strip()
    rss_items = _fetch_rss_news(limit=20)
    if not rss_items:
        tried = ", ".join([s["name"] for s in _RSS_SOURCES])
        raise NewsFetchError(f"RSS 拉取失败（可能源不可用/网络问题），已尝试：{tried}。请稍后重试。")

    if topic:
        pat = re.compile(re.escape(topic))
        filtered = [n for n in rss_items if pat.search(n["title"]) or pat.search(n.get("topic", ""))]
        if filtered:
            return filtered[:limit]

    return rss_items[:limit]

