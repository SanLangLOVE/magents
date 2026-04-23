# QA Multi-Agent Bot（真实数据 + SQLite + SSE）

一个用于面试演示的“智能问答机器人”小项目：
- 后端：FastAPI
- 前端：纯 HTML/CSS/JS（GitHub Light 风格）
- 形态：**Router 总控**根据意图分发到 Weather/News/Refund 三个子 Agent
- 数据源：
  - 天气：**中国天气网**（失败时自动降级）
  - 新闻：**RSS 多源聚合**（失败时直接报错）
  - 订单/退票：**SQLite 持久化**
- 输出：后端提供 **SSE 流式输出**（前端用 `EventSource` 边收边显示）

## 功能
- **查询天气（实时/失败提示）**：例如“北京天气怎么样”
- **查询新闻（RSS/失败提示）**：例如“今天的科技新闻”
- **退票业务（SQLite）**：例如“我要退票”→ 追问订单号（如 `A12345`）→ 写入退票记录并更新订单状态
- **SSE 流式输出**：`/api/chat/stream`

## 项目结构
- `backend/main.py`：FastAPI 入口、静态托管、`/api/chat`、`/api/chat/stream`
- `backend/agents/router.py`：RouterAgent（意图识别 + 分发）
- `backend/agents/weather.py`：WeatherAgent
- `backend/agents/news.py`：NewsAgent
- `backend/agents/refund.py`：RefundAgent（订单号提取 + SQLite 退票）
- `backend/db/database.py`：SQLite 数据层（orders/refunds）
- `backend/llm/zhipu_client.py`：智谱 GLM 客户端（可选，用于流式生成）
- `backend/tools/*.py`：联网天气/RSS 新闻 tools（失败自动降级）
- `backend/store/session_store.py`：内存会话状态（状态机：`idle` / `awaiting_order_id`）
- `static/`：前端页面与资源（`EventSource` 接 SSE）
- `scripts/start.ps1`：固定端口启动（占用则杀掉重启，Windows）
- `scripts/start.sh`：启动脚本（macOS/Linux，可读取本地 `.env`）

## 运行方式（Windows / PowerShell）

安装依赖：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

配置环境变量（不要把 key 写进代码/仓库）：

```powershell
# 可选：智谱 API Key（用于 LLM 流式输出；不设置也能跑，会改为“直接文本分段流式输出”）
$env:ZHIPU_API_KEY = "你的新Key"

# 可选：模型（默认 glm-4.7）
$env:ZHIPU_MODEL = "glm-4.7"

# 可选：SQLite 路径（默认 .\data\app.db）
$env:SQLITE_PATH = ".\data\app.db"
```

启动服务（固定端口 8000；若被占用会自动结束占用进程并重启）：

```powershell
.\scripts\start.ps1
```

换端口启动（例如 8010）：

```powershell
.\scripts\start.ps1 -Port 8010
```

浏览器打开：
- `http://127.0.0.1:8000/`

## 运行方式（macOS / Linux）

安装依赖：

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

配置环境变量（不要把 key 写进代码/仓库）：

```bash
# 可选：智谱 API Key（用于 LLM 流式输出；不设置也能跑，会改为“直接文本分段流式输出”）
export ZHIPU_API_KEY="你的新Key"

# 可选：模型（默认 glm-4.7）
export ZHIPU_MODEL="glm-4.7"

# 可选：SQLite 路径（默认 ./data/app.db）
export SQLITE_PATH="./data/app.db"
```

或复制一份本地配置文件（推荐）：

```bash
cp .env.example .env
```

启动服务：

```bash
bash scripts/start.sh 8000
```

浏览器打开：

- `http://127.0.0.1:8000/`

## 演示脚本（建议按这个走）
1. 输入：`北京天气怎么样`（走 WeatherAgent）
2. 输入：`今天科技新闻`（走 NewsAgent）
3. 输入：`我要退票`（进入 `awaiting_order_id`）
4. 输入：`A12345`（退票成功；会写入 `refunds` 并更新 `orders.status=refunded`）

## 设计说明与限制
- **多 Agent 方式**：Router 模式（退票流程中优先走 RefundAgent，避免路由误判）。
- **会话状态**：进程内内存字典保存 `session_id -> state`；多进程/重启会丢失。
- **SQLite**：默认生成在 `./data/app.db`，启动时若表为空会插入少量演示订单（仍然是“真实 DB”持久化）。
- **天气城市白名单**：目前只支持常见城市（代码内置 `city -> cityCode`），抓取失败会直接返回错误提示（不伪造数据）。
- **新闻 RSS**：内置多个 RSS 源，逐个尝试；全失败时返回错误提示（不伪造数据）。
- **安全**：请勿提交 `.env` / 不要把 API Key 写进代码；你泄露过的 key 建议立即撤销重置。

# magents
