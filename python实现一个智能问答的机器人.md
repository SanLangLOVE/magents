python。实现一个智能问答的机器人，

前端：写一个简单的前端页面 github的light风格，用户对话进行使用

需求：
多agent
tools包括：1：查询天气 2：查询新闻。
业务包括：退票的agent，需要用户订单号码。



第二版本：我需要变成真实的数据，新建一个sqlite数据库存储信息。天气从中国天气网查询，新闻也是网络搜索，封装相关tools或者skills，订单也需要。

（重要）不要把 API Key 写进文档/代码/仓库。

本项目使用环境变量读取智谱配置（推荐放到本地 `.env`，并已在 `.gitignore` 忽略）：

- `ZHIPU_API_KEY=...`（推荐）
- `ZHIPU_MODEL=glm-4.7`（可选）

示例（macOS/Linux）：

```bash
cp .env.example .env
# 然后编辑 .env，填入你的 ZHIPU_API_KEY
```
