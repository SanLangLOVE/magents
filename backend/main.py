from __future__ import annotations

import json
import time
import concurrent.futures
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.agents.router import RouterAgent
from backend.db.database import Database
from backend.llm.zhipu_client import ZhipuClient
from backend.llm.history_summary import summarize_messages
from backend.llm.intent_parser import parse_intent_with_llm
from backend.store.session_store import SessionStore


ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
ASSET_VERSION = str(int(time.time()))


app = FastAPI(title="QA Multi-Agent Bot (Mock Data)")
store = SessionStore()
db = Database.from_env()
router_agent = RouterAgent(store=store, db=db)
zhipu = ZhipuClient.from_env()

_EXEC = concurrent.futures.ThreadPoolExecutor(max_workers=4)


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1)
    message: str = Field(min_length=1)


class ChatResponse(BaseModel):
    reply: str
    agent: str
    state: dict | None = None


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/debug/config")
def debug_config() -> dict:
    # Do NOT leak secrets. Only expose whether env was loaded.
    return {
        "zhipu_enabled": zhipu is not None,
        "zhipu_model": (zhipu.model if zhipu is not None else None),
    }


@app.get("/api/conversations")
def list_conversations(limit: int = 50) -> dict:
    items = db.list_conversations(limit=int(limit))
    return {
        "items": [
            {
                "session_id": c.session_id,
                "title": c.title,
                "created_at": c.created_at,
                "updated_at": c.updated_at,
            }
            for c in items
        ]
    }


@app.get("/api/conversations/{session_id}")
def get_conversation(session_id: str, limit: int = 500) -> dict:
    messages = db.list_messages(session_id=session_id, limit=int(limit))
    return {"session_id": session_id, "messages": messages}


@app.post("/api/conversations/{session_id}/summary")
def summarize_conversation(session_id: str) -> dict:
    messages = db.list_messages(session_id=session_id, limit=1200)
    if not messages:
        return {"session_id": session_id, "summary": "该会话暂无可总结内容。", "via": "fallback"}

    # Prefer LLM if configured; otherwise deterministic fallback.
    summary: str | None = None
    via = "fallback"
    if zhipu is not None:
        # Keep prompt small-ish.
        snippet = []
        for m in messages[-60:]:
            role = m.get("role") or ""
            content = (m.get("content") or "").strip()
            if not content:
                continue
            snippet.append(f"{role}: {content}")
        system = "你是一个中文助理，请将给定的对话历史总结为简洁的要点列表。不要编造对话中没有的信息。"
        user = "对话历史：\n" + "\n".join(snippet) + "\n\n请输出：\n- 1-3 句概览\n- 关键步骤（2-6 条）\n- 结果/状态\n"
        try:
            summary = zhipu.complete(system=system, user=user, timeout_s=25.0).strip()
            if summary:
                via = "llm"
        except Exception:
            summary = None

    if not summary:
        summary = summarize_messages(messages)

    db.set_conversation_summary(session_id=session_id, summary=summary)
    db.add_message(session_id=session_id, role="assistant", content=summary, agent="summary")
    return {"session_id": session_id, "summary": summary, "via": via}


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    # Persist user message early (even if downstream fails).
    db.add_message(session_id=req.session_id, role="user", content=req.message, agent=None)

    # Optional: LLM-based intent parsing for better slot extraction.
    parsed = None
    if zhipu:
        # Always parse when LLM is available (semantic-first routing).
        try:
            parsed = parse_intent_with_llm(zhipu=zhipu, message=req.message)
        except Exception:
            parsed = None
    if parsed:
        intent = parsed["intent"]
        if intent == "weather" and parsed.get("city"):
            result = router_agent.weather_agent.handle(f"{parsed['city']}天气")
        elif intent == "news":
            kw = parsed.get("news_keyword") or ""
            result = router_agent.news_agent.handle(f"{kw}新闻" if kw else "新闻")
        elif intent == "orders":
            result = router_agent.orders_agent.handle()
        elif intent == "rebook":
            msg = parsed.get("order_id") or req.message
            result = router_agent.rebook_agent.handle(session_id=req.session_id, message=str(msg))
        elif intent == "refund":
            if parsed.get("cancel_refund"):
                st = store.get(req.session_id)
                st.flow = "idle"
                st.data.pop("order_id", None)
                result = {"reply": "已退出退票流程。", "agent": "refund", "state": store.snapshot(req.session_id)}
            else:
                msg = parsed.get("order_id") or "我要退票"
                result = router_agent.refund_agent.handle(session_id=req.session_id, message=msg)
        else:
            # Even if LLM thinks it's "chat", still run router so we can support
            # multi-turn follow-ups via SessionStore (e.g. weather follow-up questions).
            result = router_agent.handle(session_id=req.session_id, message=req.message)
    else:
        result = router_agent.handle(session_id=req.session_id, message=req.message)

    # Update lightweight session memory for multi-turn follow-ups.
    st = store.get(req.session_id)
    agent = str(result.get("agent") or "router")
    st.data["last_agent"] = agent
    if parsed and parsed.get("intent") == "weather" and parsed.get("city"):
        st.data["last_city"] = str(parsed.get("city") or "").strip()
    elif agent == "weather":
        meta = result.get("meta") or {}
        city = str(meta.get("city") or "").strip()
        if city:
            st.data["last_city"] = city

    # Persist assistant reply.
    db.add_message(session_id=req.session_id, role="assistant", content=result.get("reply", ""), agent=result.get("agent"))
    return ChatResponse(reply=result["reply"], agent=result["agent"], state=result.get("state"))


def _sse_event(*, event: str, data_obj: dict) -> str:
    data = json.dumps(data_obj, ensure_ascii=False)
    return f"event: {event}\ndata: {data}\n\n"


@app.get("/api/chat/stream")
def chat_stream(session_id: str, message: str) -> StreamingResponse:
    tool_agents = {"weather", "news", "refund", "orders", "rebook"}

    def gen():
        t0 = time.perf_counter()
        llm_parse_max_wait_ms = 6000
        # Persist user message early.
        db.add_message(session_id=session_id, role="user", content=message, agent=None)

        def since_ms() -> int:
            return int((time.perf_counter() - t0) * 1000)

        try:
            # Always emit routing/status info first so UI can show progress.
            yield ": keep-alive\n\n"

            parsed = None
            if zhipu is not None:
                # Always do semantic-first parsing, but keep SSE alive while we wait.
                yield _sse_event(event="status", data_obj={"stage": "llm_parse", "agent": "router", "elapsed_ms": since_ms()})
                fut = _EXEC.submit(parse_intent_with_llm, zhipu=zhipu, message=message)
                # IMPORTANT: Do not time out semantic parsing too aggressively.
                # If parsing is slow, falling back to rule routing can mis-route (e.g. default city),
                # which produces incorrect answers like "only Beijing weather".
                last_status_emit = 0.0
                while True:
                    if fut.done():
                        parsed = fut.result()
                        break
                    if since_ms() >= llm_parse_max_wait_ms:
                        # Fall back to rule-based routing to keep UX responsive.
                        parsed = None
                        break
                    yield ": keep-alive\n\n"
                    now = time.time()
                    # Throttle status spam: at most 1 per second.
                    if now - last_status_emit >= 1.0:
                        yield _sse_event(
                            event="status",
                            data_obj={"stage": "llm_parse_wait", "agent": "router", "elapsed_ms": since_ms()},
                        )
                        last_status_emit = now
                    time.sleep(0.2)

            # Dispatch based on parsed intent if available, else fallback to rule router.
            if parsed:
                intent = parsed["intent"]
                if intent == "weather" and parsed.get("city"):
                    result = router_agent.weather_agent.handle(f"{parsed['city']}天气")
                elif intent == "news":
                    kw = parsed.get("news_keyword") or ""
                    result = router_agent.news_agent.handle(f"{kw}新闻" if kw else "新闻")
                elif intent == "orders":
                    result = router_agent.orders_agent.handle()
                elif intent == "rebook":
                    # Prefer passing order_id if parsed; allow agent to ask follow-ups.
                    msg = parsed.get("order_id") or message
                    result = router_agent.rebook_agent.handle(session_id=session_id, message=str(msg))
                elif intent == "refund":
                    if parsed.get("cancel_refund"):
                        st = store.get(session_id)
                        st.flow = "idle"
                        st.data.pop("order_id", None)
                        result = {"reply": "已退出退票流程。", "agent": "refund", "state": store.snapshot(session_id)}
                    else:
                        msg = parsed.get("order_id") or "我要退票"
                        result = router_agent.refund_agent.handle(session_id=session_id, message=msg)
                else:
                    # Same as /api/chat: keep router in the loop for multi-turn follow-ups.
                    result = router_agent.handle(session_id=session_id, message=message)
            else:
                result = router_agent.handle(session_id=session_id, message=message)

            agent = result.get("agent", "router")
            raw_reply = result.get("reply", "")

            # Update lightweight session memory for multi-turn follow-ups.
            st = store.get(session_id)
            st.data["last_agent"] = str(agent or "router")
            if parsed and parsed.get("intent") == "weather" and parsed.get("city"):
                st.data["last_city"] = str(parsed.get("city") or "").strip()
            elif agent == "weather":
                meta = result.get("meta") or {}
                city = str(meta.get("city") or "").strip()
                if city:
                    st.data["last_city"] = city

            yield _sse_event(event="status", data_obj={"stage": "routed", "agent": agent, "elapsed_ms": since_ms()})

            if agent == "chat":
                system = "你是一个中文助理，请自然地与用户对话，简洁清晰。"
                user = message.strip()
            else:
                system = "你是一个中文助理。请将给定信息用简洁自然的中文回复用户。避免编造。"
                user = (
                    "用户问题：{q}\n\n"
                    "已获取到的信息：\n{info}\n\n"
                    "请直接给出回复。"
                ).format(q=message.strip(), info=raw_reply.strip())

            # Tool-based agents:
            # - If LLM is configured: ask LLM to summarize naturally (streaming).
            # - Else: stream tool output directly (deterministic).
            if agent in tool_agents:
                yield _sse_event(event="status", data_obj={"stage": "tool_ready", "agent": agent, "elapsed_ms": since_ms()})
                if zhipu is None:
                    yield _sse_event(event="status", data_obj={"stage": "stream_start", "agent": agent, "elapsed_ms": since_ms()})
                    chunk = ""
                    for ch in raw_reply:
                        chunk += ch
                        if len(chunk) >= 20 or ch in "\n。！？":
                            yield _sse_event(event="delta", data_obj={"text": chunk})
                            chunk = ""
                    if chunk:
                        yield _sse_event(event="delta", data_obj={"text": chunk})
                    yield _sse_event(event="status", data_obj={"stage": "stream_done", "agent": agent, "elapsed_ms": since_ms()})
                    db.add_message(session_id=session_id, role="assistant", content=raw_reply, agent=agent)
                    yield _sse_event(event="status", data_obj={"stage": "persisted", "agent": agent, "elapsed_ms": since_ms()})
                    yield _sse_event(event="done", data_obj={"agent": agent, "elapsed_ms": since_ms()})
                    return

                yield _sse_event(event="status", data_obj={"stage": "llm_start", "agent": agent, "elapsed_ms": since_ms()})
                tool_system = "你是一个中文助理。请基于给定的工具结果，用自然、简洁、友好的中文回复用户。不要编造工具未提供的信息。"
                tool_user = (
                    "用户输入：{q}\n\n"
                    "工具结果：\n{info}\n\n"
                    "请直接给出最终回复。"
                ).format(q=message.strip(), info=raw_reply.strip())
                full = ""
                try:
                    started_stream = False
                    for delta in zhipu.stream_chat(system=tool_system, user=tool_user):
                        if not started_stream:
                            yield _sse_event(event="status", data_obj={"stage": "llm_stream", "agent": agent, "elapsed_ms": since_ms()})
                            started_stream = True
                        full += str(delta)
                        yield _sse_event(event="delta", data_obj={"text": delta})
                    yield _sse_event(event="status", data_obj={"stage": "llm_done", "agent": agent, "elapsed_ms": since_ms()})
                except Exception:
                    # Degrade gracefully: stream the tool output directly.
                    yield _sse_event(event="status", data_obj={"stage": "llm_failed_fallback", "agent": agent, "elapsed_ms": since_ms()})
                    yield _sse_event(event="status", data_obj={"stage": "stream_start", "agent": agent, "elapsed_ms": since_ms()})
                    chunk = ""
                    for ch in raw_reply:
                        chunk += ch
                        if len(chunk) >= 20 or ch in "\n。！？":
                            yield _sse_event(event="delta", data_obj={"text": chunk})
                            chunk = ""
                    if chunk:
                        yield _sse_event(event="delta", data_obj={"text": chunk})
                    yield _sse_event(event="status", data_obj={"stage": "stream_done", "agent": agent, "elapsed_ms": since_ms()})
                    full = raw_reply
                db.add_message(session_id=session_id, role="assistant", content=full, agent=agent)
                yield _sse_event(event="status", data_obj={"stage": "persisted", "agent": agent, "elapsed_ms": since_ms()})
                yield _sse_event(event="done", data_obj={"agent": agent, "elapsed_ms": since_ms()})
                return

            if zhipu is None:
                # 无 key：工具类 agent 仍可流式；通用聊天则提示需配置 key
                if agent == "chat":
                    msg = "未配置 ZHIPU_API_KEY，无法进行通用聊天。"
                    yield _sse_event(event="delta", data_obj={"text": msg})
                    db.add_message(session_id=session_id, role="assistant", content=msg, agent=agent)
                    yield _sse_event(event="done", data_obj={"agent": agent, "elapsed_ms": since_ms()})
                    return

                # 工具类：直接用原文本分段流式输出，保证 SSE 能演示
                chunk = ""
                for ch in raw_reply:
                    chunk += ch
                    if len(chunk) >= 20 or ch in "\n。！？":
                        yield _sse_event(event="delta", data_obj={"text": chunk})
                        chunk = ""
                if chunk:
                    yield _sse_event(event="delta", data_obj={"text": chunk})
                db.add_message(session_id=session_id, role="assistant", content=raw_reply, agent=agent)
                yield _sse_event(event="done", data_obj={"agent": agent, "elapsed_ms": since_ms()})
                return

            yield _sse_event(event="status", data_obj={"stage": "llm_start", "agent": agent, "elapsed_ms": since_ms()})

            full = ""
            try:
                started_stream = False
                for delta in zhipu.stream_chat(system=system, user=user):
                    if not started_stream:
                        yield _sse_event(event="status", data_obj={"stage": "llm_stream", "agent": agent, "elapsed_ms": since_ms()})
                        started_stream = True
                    full += str(delta)
                    yield _sse_event(event="delta", data_obj={"text": delta})
                yield _sse_event(event="status", data_obj={"stage": "llm_done", "agent": agent, "elapsed_ms": since_ms()})
            except Exception:
                # If LLM fails, fall back to deterministic output so SSE stays usable.
                yield _sse_event(event="status", data_obj={"stage": "llm_failed_fallback", "agent": agent, "elapsed_ms": since_ms()})
                yield _sse_event(event="status", data_obj={"stage": "stream_start", "agent": agent, "elapsed_ms": since_ms()})
                fallback = raw_reply if agent != "chat" else "LLM 调用失败（请检查 ZHIPU_API_KEY 是否有效），已切换为非 LLM 模式。"
                chunk = ""
                for ch in fallback:
                    chunk += ch
                    if len(chunk) >= 20 or ch in "\n。！？":
                        yield _sse_event(event="delta", data_obj={"text": chunk})
                        chunk = ""
                if chunk:
                    yield _sse_event(event="delta", data_obj={"text": chunk})
                yield _sse_event(event="status", data_obj={"stage": "stream_done", "agent": agent, "elapsed_ms": since_ms()})
                full = fallback
            db.add_message(session_id=session_id, role="assistant", content=full, agent=agent)
            yield _sse_event(event="status", data_obj={"stage": "persisted", "agent": agent, "elapsed_ms": since_ms()})
            yield _sse_event(event="done", data_obj={"agent": agent, "elapsed_ms": since_ms()})
        except Exception as e:
            # Avoid SSE event name "error": it collides with EventSource connection errors in browsers.
            yield _sse_event(
                event="stream_error",
                data_obj={"message": str(e), "elapsed_ms": since_ms()},
            )

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/")
def index() -> HTMLResponse:
    # Keep HTML minimal and uncacheable; UI is created by JS to avoid stale HTML caching.
    html = f"""<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>智能问答机器人</title>
    <link rel="stylesheet" href="/static/styles.css?v={ASSET_VERSION}" />
  </head>
  <body>
    <script src="/static/app.js?v={ASSET_VERSION}"></script>
  </body>
</html>
"""
    return HTMLResponse(
        html,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
        },
    )


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

