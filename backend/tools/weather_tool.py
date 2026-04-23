from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
import urllib.parse


_CITY_CODE = {
    "北京": "101010100",
    "上海": "101020100",
    "广州": "101280101",
    "深圳": "101280601",
    "杭州": "101210101",
    "南京": "101190101",
    "苏州": "101190401",
    "无锡": "101190201",
    "成都": "101270101",
    "重庆": "101040100",
    "武汉": "101200101",
    "西安": "101110101",
    "天津": "101030100",
    "长沙": "101250101",
    "郑州": "101180101",
    "青岛": "101120201",
    "厦门": "101230201",
    "福州": "101230101",
    "合肥": "101220101",
    "昆明": "101290101",
    "南昌": "101240101",
}

_CITY_SEARCH_RE = re.compile(r"^[^=]*=\s*(\[[\s\S]*\])\s*$")


class WeatherFetchError(RuntimeError):
    pass


def _http_get(url: str, timeout_s: float = 6.0, *, referer: str | None = None) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            **({"Referer": referer} if referer else {}),
        },
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return resp.read()


def _try_weather_com_cn(city_code: str) -> dict | None:
    # 老接口：cityinfo，通常较稳定（字段：weatherinfo -> weather/temp1）
    url = f"http://www.weather.com.cn/data/cityinfo/{city_code}.html"
    try:
        raw = _http_get(url, referer="http://www.weather.com.cn/")
        payload = json.loads(raw.decode("utf-8", errors="ignore"))
        info = payload.get("weatherinfo") or {}
        city = info.get("city")
        condition = info.get("weather")
        # temp1 形如 "18℃"
        temp1 = str(info.get("temp1") or "")
        temp_c = None
        for ch in temp1:
            if ch.isdigit():
                # 粗解析：取前两位数字
                break
        digits = "".join([c for c in temp1 if c.isdigit()])
        if digits:
            temp_c = int(digits[:2])
        if city and condition and temp_c is not None:
            return {"city": city, "condition": condition, "temp_c": temp_c}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return None
    return None


def _try_weather_com_cn_sk(city_code: str) -> dict | None:
    # 备用接口：sk（实况），字段：weatherinfo -> temp/WD
    url = f"http://www.weather.com.cn/data/sk/{city_code}.html"
    try:
        raw = _http_get(url, referer="http://www.weather.com.cn/")
        payload = json.loads(raw.decode("utf-8", errors="ignore"))
        info = payload.get("weatherinfo") or {}
        city = info.get("city")
        temp = info.get("temp")
        wd = info.get("WD")  # 风向
        ws = info.get("WS")  # 风力
        sd = info.get("SD")  # 湿度
        if city and temp:
            try:
                temp_c = int(str(temp).strip())
            except ValueError:
                return None
            return {
                "city": city,
                "temp_c": temp_c,
                "wind_dir": (wd or "").strip() or None,
                "wind_scale": (ws or "").strip() or None,
                "humidity": (sd or "").strip() or None,
            }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return None
    return None


_D1_JSON_RE = re.compile(r"=\s*(\{.*\})\s*;?\s*$", re.DOTALL)


def _try_weather_com_cn_d1(city_code: str) -> dict | None:
    # 备用接口：d1.weather.com.cn/sk_2d/<code>.html
    # 返回形如：var dataSK = {...};
    url = f"http://d1.weather.com.cn/sk_2d/{city_code}.html"
    referer = f"http://www.weather.com.cn/weather1d/{city_code}.shtml"
    try:
        raw = _http_get(url, timeout_s=8.0, referer=referer)
        text = raw.decode("utf-8", errors="ignore").strip()
        m = _D1_JSON_RE.search(text)
        if not m:
            return None
        obj = json.loads(m.group(1))
        city = (obj.get("cityname") or obj.get("name") or obj.get("city") or "").strip()
        temp = obj.get("temp")
        if not city or temp is None:
            return None
        try:
            # d1 endpoint may return decimals like "13.9"
            temp_c = int(float(str(temp).strip()))
        except (ValueError, TypeError):
            return None
        weather = (obj.get("weather") or "").strip() or None
        wd = (obj.get("WD") or obj.get("wd") or "").strip() or None
        ws = (obj.get("WS") or obj.get("ws") or "").strip() or None
        sd = (obj.get("SD") or obj.get("sd") or "").strip() or None
        return {
            "city": city,
            "temp_c": temp_c,
            "condition": weather,
            "wind_dir": wd,
            "wind_scale": ws,
            "humidity": sd,
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return None
    return None


def _resolve_city_code(city: str) -> str | None:
    city = (city or "").strip()
    if not city:
        return None
    if city in _CITY_CODE:
        return _CITY_CODE[city]

    # Use weather.com.cn search endpoint to resolve city->code dynamically.
    # Response example: var city_data = [{"ref":"101190401~suzhou~苏州~Suzhou~江苏",...}, ...]
    url = "http://toy1.weather.com.cn/search?cityname=" + urllib.parse.quote(city)
    referer = "http://www.weather.com.cn/"
    try:
        raw = _http_get(url, timeout_s=8.0, referer=referer)
        text = raw.decode("utf-8", errors="ignore").strip()
        # Some responses are wrapped in parentheses like: ([{...},{...}])
        if text.startswith("(") and text.endswith(")"):
            text = text[1:-1].strip()
        # Strip leading "var xxx =" if present.
        if "=" in text and text.lstrip().startswith("var"):
            text = text.split("=", 1)[1].strip()
        m = _CITY_SEARCH_RE.search(text)
        if m:
            text = m.group(1)
        data = json.loads(text)
        if not isinstance(data, list) or not data:
            return None
        # Prefer exact cityname match if available.
        for item in data:
            try:
                ref = str(item.get("ref") or "")
                parts = ref.split("~")
                if len(parts) >= 3 and parts[2] == city:
                    code = parts[0]
                    _CITY_CODE[city] = code
                    return code
            except Exception:
                continue
        # Fuzzy match: allow abbreviations like “香港” matching “香港特别行政区”.
        for item in data:
            try:
                ref = str(item.get("ref") or "")
                parts = ref.split("~")
                if len(parts) >= 3 and city and city in parts[2]:
                    code = parts[0]
                    _CITY_CODE[city] = code
                    return code
            except Exception:
                continue
        ref = str(data[0].get("ref") or "")
        parts = ref.split("~")
        if len(parts) >= 1 and parts[0]:
            _CITY_CODE[city] = parts[0]
            return parts[0]
    except Exception:
        return None
    return None


def resolve_city_code(city: str) -> str | None:
    return _resolve_city_code(city)


def get_weather(city: str) -> dict:
    city = (city or "").strip() or "北京"
    code = _resolve_city_code(city)
    if not code:
        raise WeatherFetchError(f"暂不支持城市“{city}”（未能解析到城市编码）。")

    # Retry with two strategies (cityinfo -> sk), 2 attempts with small backoff.
    last: dict | None = None
    for attempt in range(2):
        # Prefer real-time sources first.
        last = _try_weather_com_cn_sk(code) or _try_weather_com_cn_d1(code) or _try_weather_com_cn(code)
        if last:
            break
        time.sleep(0.3 * (attempt + 1))

    if not last:
        raise WeatherFetchError("从中国天气网抓取失败（可能被限流/接口变更/网络问题），请稍后重试。")

    last["source"] = "weather.com.cn"
    return last

