# 测试用例（手工 E2E + 接口命令）

适用版本：当前仓库（FastAPI + SQLite + RSS + 中国天气网 + SSE）。

> 说明：天气/新闻为**严格真实数据**策略：抓取失败会返回明确错误文案，不允许“伪造/降级数据”。

## 0. 启动前检查
- 确认 Python 可用：`python --version`
- 安装依赖：`pip install -r requirements.txt`

### 可选：启用智谱通用聊天（SSE 流式）
PowerShell（同一窗口里设置环境变量再启动）：

```powershell
$env:ZHIPU_API_KEY="你的key"
$env:ZHIPU_MODEL="glm-4.7"
.\scripts\start.ps1 -Port 8010
```

不设置 key 时：通用聊天会提示未配置。

## 1. 页面手工用例（浏览器）
打开：`http://127.0.0.1:<PORT>/`

### 1.1 SSE 基线（必须有流式）
- **步骤**：输入“你好”发送
- **预期**：
  - meta 会显示类似：`routed → llm_start | agent: chat`
  - 回复内容逐步出现（不是一次性整段出现）

### 1.2 天气（成功/失败）
- **步骤**：输入“北京天气怎么样”发送
- **预期**：
  - meta：`routed → tool_ready | agent: weather`
  - 成功时：回复包含“（实时）”
  - 失败时：回复以“天气查询失败：”开头（不应出现任何伪造天气）

### 1.3 新闻（成功/失败）
- **步骤**：输入“今天科技新闻”发送
- **预期**：
  - meta：`routed → tool_ready | agent: news`
  - 成功时：返回 3-5 条 RSS 标题
  - 失败时：回复以“新闻查询失败：”开头（不应出现 mock 新闻）

### 1.4 退票（SQLite）
- **步骤**：
  1) 输入“我要退票”发送（触发追问）
  2) 输入订单号 `C24680`（或 `A12345` / `B67890`）发送
- **预期**：
  - meta：`routed → tool_ready | agent: refund`
  - 首次退票成功会更新订单状态为 `refunded`
  - 重复退票提示不可重复

## 2. 接口测试命令（PowerShell / 可复制）
将 `<PORT>` 替换为实际端口（例如 8010）。

### 2.1 健康检查

```powershell
Invoke-RestMethod http://127.0.0.1:<PORT>/api/health
```

### 2.2 非流式对话（便于快速定位 agent）

```powershell
Invoke-RestMethod http://127.0.0.1:<PORT>/api/chat -Method Post -ContentType "application/json" -Body '{"session_id":"tc1","message":"今天科技新闻"}'
Invoke-RestMethod http://127.0.0.1:<PORT>/api/chat -Method Post -ContentType "application/json" -Body '{"session_id":"tc2","message":"北京天气怎么样"}'
Invoke-RestMethod http://127.0.0.1:<PORT>/api/chat -Method Post -ContentType "application/json" -Body '{"session_id":"tc3","message":"我要退票"}'
Invoke-RestMethod http://127.0.0.1:<PORT>/api/chat -Method Post -ContentType "application/json" -Body '{"session_id":"tc3","message":"C24680"}'
```

### 2.3 SSE 流式（验证 status/delta/done）
说明：PowerShell 对 SSE 支持一般，推荐用浏览器；这里给一个最小 curl 示例（Windows 10 可能自带 curl）。

```bash
curl -N "http://127.0.0.1:<PORT>/api/chat/stream?session_id=tc_stream&message=%E4%BD%A0%E5%A5%BD"
```

## 3. 自动化回归（pytest）

```bash
pytest -q
```

也可以复用已启动服务：

```powershell
$env:BASE_URL="http://127.0.0.1:8010"
pytest -q
```

