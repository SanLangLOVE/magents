# 测试报告（智能问答机器人）

## 1. 测试信息
- **项目**：智能问答机器人（FastAPI + SQLite + RSS + 中国天气网 + SSE + 多 Agent Router）
- **测试日期**：2026-04-23
- **测试策略**：严格真实数据（天气/新闻抓取失败即报错，不允许伪造/降级）
- **测试范围**：
  - 天气（中国天气网）
  - 新闻（RSS）
  - 退票（SQLite orders/refunds）
  - SSE 流式（`/api/chat/stream`：status/delta/done）
  - 通用聊天（ChatAgent + 智谱，若配置 key）

## 2. 测试环境
- **OS**：Windows 10（用户环境）
- **Python**：以本机环境为准（建议 3.10+）
- **依赖**：见 `requirements.txt`

## 3. 测试方法
### 3.1 手工 E2E
手工用例与接口命令见 `TEST_CASES.md`。

### 3.2 自动化回归（pytest）
- 目录：`tests/`
- 运行方式：
  - **方式 A（推荐）**：直接执行 `pytest -q`（测试会自行启动 uvicorn 到随机端口）
  - **方式 B**：复用已启动服务：

```powershell
$env:BASE_URL="http://127.0.0.1:8010"
pytest -q
```

## 4. 自动化测试结果（本次执行）
执行命令：

```bash
pytest -q
```

结果：
- **8 passed** ✅
- 用时约 **5-6s**（因网络/机器波动可能变化）

覆盖项：
- `test_health.py`：`/api/health`
- `test_chat_stream.py`：SSE 基线（status 事件）+ 必须出现 done
- `test_weather.py`：北京天气（实时或明确失败）+ 不支持城市明确失败
- `test_news.py`：RSS 返回结构或明确失败
- `test_refund_sqlite.py`：退票流程写入 SQLite（orders 状态与 refunds 记录）
- `test_start_script.py`：`scripts/start.ps1` 能指定端口启动服务（冒烟）

## 5. 发现的问题与修复记录
### 5.1 天气抓取不稳定
- **现象**：`cityinfo` 入口在部分网络环境下失败频繁。
- **修复**：增加备用抓取路径（`/data/sk/<citycode>.html`）+ headers（Referer/Accept-Language）+ 轻量重试。
- **结论**：抓取成功率显著提升；失败时仍会返回明确错误文案（符合严格策略）。

### 5.2 “不支持城市”用例误判
- **现象**：用户输入“火星天气怎么样”时，由于城市未命中白名单正则，默认走“北京”，导致用例不符合预期。
- **修复**：增加 `<X>天气` 的提取逻辑，把 X 当作 city 传给 tool，从而返回“暂不支持城市”的明确错误。

### 5.3 SSE 首包慢/误报
- **现象**：LLM 流式首 token 慢时，前端可能误报 “SSE 连接异常”。\n- **修复**：后端 stream 先发送 keep-alive 与 status 事件；前端对 error 事件做“已收到内容/已 done 则不报错”的处理。\n- **结论**：首包可观测、误报显著减少。\n+
### 5.4 启动脚本稳定性
- **现象**：端口占用与 uvicorn reload 进程树导致 kill 不稳定；参数解析对 PowerShell 位置敏感。\n- **修复**：`param(...)` 放脚本首部；支持 `-Port` 切换端口；kill 逻辑加入重试；新增自动化冒烟用例验证可启动。\n+
## 6. 风险与建议（面试/上线角度）\n- **外部依赖波动**：天气与 RSS 源可能限流/变更。严格策略下会失败并提示；如需更稳建议引入多源或缓存。\n- **SQLite 并发**：单机演示 OK；多实例/并发更高需迁移到服务化 DB。\n- **密钥安全**：禁止把 key 写入 md/代码；只用环境变量/密钥管理服务。\n- **可观测性**：建议加结构化日志（agent/tool/耗时）与简单 trace id，便于定位慢点。\n+
