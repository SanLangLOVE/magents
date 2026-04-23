# Agent & Tool 总览（当前项目）

本文总结当前仓库里已有的 agent 数量、各自职责、提示词（prompt）与工具（tool）依赖，并用流程图说明一次请求的完整调用链路。

## 你目前有多少个 Agent？

**业务 Agent（`backend/agents/`）共 7 个：**

- **`router`**：`RouterAgent`（意图识别 + 分发 + 简单状态机守护）
- **`weather`**：`WeatherAgent`（城市提取 + 天气查询）
- **`news`**：`NewsAgent`（主题/关键词提取 + RSS 新闻查询）
- **`refund`**：`RefundAgent`（退票流程：追问订单号 + SQLite 更新）
- **`orders`**：`OrdersAgent`（查询订单 + 退票记录，来自 SQLite）
- **`rebook`**：`RebookAgent`（重新预定流程：追问信息 + SQLite 新建订单）
- **`chat`**：`ChatAgent`（兜底聊天：把问题原样交给主 SSE 处理里的 LLM）

**“系统内置 agent 名称（非 `backend/agents/` 类）”还包括：**

- **`summary`**：会话总结（`POST /api/conversations/{session_id}/summary` 时落库的 `agent="summary"`）

> 说明：这里把“agent”按 UI/DB 中 `agent` 字段的语义统计；`summary` 虽然不是一个 `Agent` 类，但会在消息记录与 UI meta 中以 agent 身份出现。

## 每个 Agent 的提示词（Prompt）与工具（Tool）

### `router`（RouterAgent）

- **位置**：`backend/agents/router.py`
- **职责**：
  - 规则路由：基于关键词/正则把用户输入分发到各子 agent
  - 状态机守护：若会话处于退票/重订流程中，优先保持在对应流程
- **提示词**：无（纯规则）
- **工具/依赖**：
  - 子 agent：`weather/news/refund/rebook/orders/chat`
  - 会话状态：`SessionStore`
  - 订单/消息存储：`Database`（主要由子 agent 使用）

### `weather`（WeatherAgent）

- **位置**：`backend/agents/weather.py`
- **职责**：
  - 从文本中提取城市候选（`"<城市>天气"` + 任意中文串兜底），选择最可能城市
  - 调用天气 tool 获取实时信息，失败时返回明确错误
- **提示词**：无（纯规则）
- **工具/依赖**：
  - `resolve_city_code(city)`：城市名→城市编码（必要时调用中国天气网搜索接口动态解析）
  - `get_weather(city)`：抓取实时天气（多个 endpoint + 轻量重试）
  - 实现文件：`backend/tools/weather_tool.py`

### `news`（NewsAgent）

- **位置**：`backend/agents/news.py`
- **职责**：
  - 从文本里提取主题（科技/财经/体育/…）或“xx新闻”里的关键词
  - 调用 RSS 聚合工具返回 5 条新闻（带来源与链接）
- **提示词**：无（纯规则）
- **工具/依赖**：
  - `get_news(topic, limit=5)`：RSS 拉取 + 解析 + 可选关键词过滤
  - 实现文件：`backend/tools/news_tool.py`

### `refund`（RefundAgent）

- **位置**：`backend/agents/refund.py`
- **职责**：
  - 退票流程：提取订单号；没有就追问；有就查库并更新订单状态、写入退票记录
- **提示词**：无（纯规则 + DB 操作）
- **工具/依赖**：
  - `SessionStore`：保存/读取流程状态（`awaiting_order_id`）
  - `Database`：`get_order / mark_refunded / create_refund`

### `orders`（OrdersAgent）

- **位置**：`backend/agents/orders.py`
- **职责**：列出 SQLite 中最近订单及其退票记录摘要
- **提示词**：无
- **工具/依赖**：
  - `Database`：`list_orders / list_refunds`

### `rebook`（RebookAgent）

- **位置**：`backend/agents/rebook.py`
- **职责**：
  - 重订流程：确认原订单存在且已退款（`refunded`）
  - 追问重订关键信息，随后创建一个新订单（演示写入 SQLite）
- **提示词**：无（流程对话由代码拼接固定文案）
- **工具/依赖**：
  - `SessionStore`：流程状态（`awaiting_rebook_order_id / awaiting_rebook_details`）
  - `Database`：`get_order / create_order`

### `chat`（ChatAgent）

- **位置**：`backend/agents/chat.py`
- **职责**：兜底把用户输入交给主流程（SSE）里的 LLM 来生成回复
- **提示词**：
  - **聊天 system**（在 `backend/main.py` SSE 中拼装）：
    - `你是一个中文助理，请自然地与用户对话，简洁清晰。`
- **工具/依赖**：
  - LLM：`ZhipuClient.stream_chat()`（如果启用）

### `summary`（对话总结）

- **位置**：`backend/main.py` 的 `POST /api/conversations/{session_id}/summary`
- **提示词**（如果启用 LLM）：
  - system：`你是一个中文助理，请将给定的对话历史总结为简洁的要点列表。不要编造对话中没有的信息。`
  - user：拼装最近对话片段，并要求输出「概览/关键步骤/结果状态」
- **工具/依赖**：
  - LLM：`ZhipuClient.complete()`（可选）
  - Fallback：`backend/llm/history_summary.py::summarize_messages`（无 key 或失败）
  - DB：写 `conversations.summary` + 追加 `agent="summary"` 的消息

## 路由/生成涉及到的 LLM 提示词（集中说明）

### 1) 意图解析（Semantic-first routing）

- **位置**：`backend/llm/intent_parser.py::parse_intent_with_llm`
- **system prompt（关键点）**：
  - 要求 **“只输出严格 JSON”**
  - schema：`intent/city/news_keyword/order_id/cancel_refund`
  - intent 枚举：`weather|news|refund|orders|rebook|chat`

### 2) 工具类 agent 的“自然语言总结”提示词

当路由到工具类 agent（weather/news/refund/orders/rebook）后：

- **位置**：`backend/main.py` SSE 分支（`agent in tool_agents`）
- **system**：
  - `你是一个中文助理。请基于给定的工具结果，用自然、简洁、友好的中文回复用户。不要编造工具未提供的信息。`
- **user 模板**：
  - ```
    用户输入：{q}

    工具结果：
    {info}

    请直接给出最终回复。
    ```

### 3) 非工具类（chat）直接生成提示词

当 `agent == "chat"`：

- **system**：`你是一个中文助理，请自然地与用户对话，简洁清晰。`
- **user**：用户原问题 `message`

## 工具（Tools）清单

### 天气工具

- **文件**：`backend/tools/weather_tool.py`
- **对外函数**：
  - `resolve_city_code(city) -> city_code | None`
  - `get_weather(city) -> dict`（内部会多 endpoint + 轻量重试）
- **数据源**：中国天气网相关接口（`weather.com.cn` / `d1.weather.com.cn`）

### 新闻工具

- **文件**：`backend/tools/news_tool.py`
- **对外函数**：
  - `get_news(topic=None, limit=5) -> list[dict]`
- **数据源**：RSS 多源（Solidot/OSChina/ifanr/V2EX/…），逐个尝试，全部失败才报错

### 数据与会话“基础设施”（可视为内部 tool）

- **SQLite**：`backend/db/database.py::Database`
  - 表：`orders/refunds/conversations/messages`
  - 被 `refund/orders/rebook` 使用；主流程也负责落用户/助手消息
- **会话状态**：`backend/store/session_store.py::SessionStore`
  - 进程内状态机：`idle/awaiting_order_id/awaiting_rebook_order_id/awaiting_rebook_details`

## 调用流程（SSE）— 流程图

下面以 `GET /api/chat/stream` 为例（前端 `EventSource`）。

```mermaid
flowchart TD
  U[用户输入] --> FE[前端 static/app.js<br/>EventSource 打开 SSE]
  FE --> SSE[后端 /api/chat/stream]

  SSE --> DBU[DB: add_message(user)]
  DBU --> KP[: keep-alive]

  SSE -->|若配置 ZHIPU_API_KEY| P0[status: llm_parse]
  P0 --> P1[后台线程 parse_intent_with_llm]
  P1 -->|未完成| P2[status: llm_parse_wait (每秒最多1次)]
  P2 --> P1
  P1 -->|完成/超时| R0[路由/分发]

  SSE -->|未配置 key 或解析失败| R0[路由/分发]
  R0 --> S1[status: routed + agent 名]

  S1 -->|agent in tool_agents| T0[status: tool_ready]
  T0 --> TA[调用对应 Agent.handle()<br/>得到 raw_reply(工具结果/DB结果)]

  TA -->|无 key 或 LLM失败| ST0[status: stream_start]
  ST0 --> D0[event: delta… 直出分段]
  D0 --> ST1[status: stream_done]

  TA -->|有 key| L0[status: llm_start]
  L0 -->|首次 delta 前| L1[status: llm_stream]
  L1 --> D1[event: delta… LLM 流式输出]
  D1 --> L2[status: llm_done]

  S1 -->|agent == chat| C0[status: llm_start]
  C0 -->|首次 delta 前| C1[status: llm_stream]
  C1 --> DC[event: delta… LLM 流式输出]
  DC --> C2[status: llm_done]

  ST1 --> PERS[DB: add_message(assistant)]
  L2 --> PERS
  C2 --> PERS

  PERS --> PS[status: persisted]
  PS --> DONE[event: done]

  SSE -->|异常| ERR[event: stream_error]
```

## 备注：前端如何展示链路

- 前端会把所有 `event: status` 的 `stage` 按顺序拼成 `a → b → c` 的“分析链路”
- `done` / `stream_error` 会改变 meta badge：完成（对勾）/失败（叉）；其余为进行中（旋转）

