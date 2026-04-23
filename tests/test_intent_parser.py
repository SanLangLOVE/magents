from __future__ import annotations

import os

import pytest

from backend.llm.intent_parser import _extract_json_object, parse_intent_with_llm
from backend.llm.zhipu_client import ZhipuClient


def test_extract_json_object_plain() -> None:
    obj = _extract_json_object('{"intent":"weather","city":"北京","news_keyword":"","order_id":"","cancel_refund":false}')
    assert obj and obj["intent"] == "weather"


def test_extract_json_object_wrapped() -> None:
    obj = _extract_json_object('xxx {"intent":"news","city":"","news_keyword":"AI","order_id":"","cancel_refund":false} yyy')
    assert obj and obj["intent"] == "news"


def test_extract_json_object_rebook_shape() -> None:
    obj = _extract_json_object('{"intent":"rebook","city":"","news_keyword":"","order_id":"A12345","cancel_refund":false}')
    assert obj and obj["intent"] == "rebook"


def test_llm_parse_optional_integration() -> None:
    if not os.getenv("ZHIPU_API_KEY"):
        pytest.skip("ZHIPU_API_KEY not set")
    z = ZhipuClient.from_env()
    assert z is not None
    parsed = parse_intent_with_llm(zhipu=z, message="帮我查下北京天气怎么样，适合出行吗？")
    assert parsed is not None
    assert parsed["intent"] in {"weather", "chat"}
    if parsed["intent"] == "weather":
        assert parsed["city"]

