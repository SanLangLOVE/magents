from __future__ import annotations

import re

from backend.tools.weather_tool import WeatherFetchError, get_weather, resolve_city_code


_CITY_NEAR_WEATHER_RE = re.compile(r"([\u4e00-\u9fff]{2,10})天气")
_CJK_SEQ_RE = re.compile(r"[\u4e00-\u9fff]{2,10}")


class WeatherAgent:
    name = "weather"

    def handle(self, message: str) -> dict:
        msg = (message or "").strip()
        # City extraction strategy:
        # 1) If we see "<X>天气", try X (but X may include prefixes like "帮我查下北京").
        # 2) Otherwise, try to resolve any 2-10 CJK substring in the message as a city.
        # This avoids mis-parsing "帮我查下北京天气..." as city="帮我查下北京".
        candidates: list[str] = []
        m2 = _CITY_NEAR_WEATHER_RE.search(msg)
        if m2:
            candidates.append(m2.group(1))

        # Add other possible city tokens, prefer shorter ones first (e.g., 北京 over 帮我查下北京).
        seen = set(candidates)
        for s in _CJK_SEQ_RE.findall(msg):
            if s not in seen:
                candidates.append(s)
                seen.add(s)

        # Try to resolve candidates, preferring:
        # - substrings closest to the end (often the actual city)
        # - shorter strings
        def score(s: str) -> tuple[int, int]:
            return (-msg.rfind(s), len(s))

        candidates.sort(key=score)

        city = "北京"
        for c in candidates:
            if resolve_city_code(c):
                city = c
                break

        try:
            data = get_weather(city)
            parts = [f"{data['city']}：{data['temp_c']}℃"]
            if data.get("condition"):
                parts.append(str(data["condition"]))
            wind_dir = data.get("wind_dir")
            wind_scale = data.get("wind_scale")
            if wind_dir or wind_scale:
                w = "".join([str(x) for x in [wind_dir or "", wind_scale or ""] if x])
                parts.append(w)
            if data.get("humidity"):
                parts.append(f"湿度{data['humidity']}")
            reply = "，".join(parts) + "（实时，中国天气网）"
            return {"reply": reply, "agent": self.name, "state": None, "meta": {"city": data.get("city") or city}}
        except WeatherFetchError as e:
            return {
                "reply": f"天气查询失败：{e}",
                "agent": self.name,
                "state": None,
                "meta": {"city": city},
            }

