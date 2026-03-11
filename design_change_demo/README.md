# 设计图片生成判断 Demo

基于大模型判断用户发言是否需要生成设计图片，支持文生图（t2i）和图生图（i2i）。

## 技术栈

- 后端: Python / FastAPI
- 前端: Vue 3 (CDN, 无需构建)
- 大模型: 通过环境变量配置，默认 DeepSeek (deepseek-chat)

## 快速启动

```bash
cd design_change_demo/backend

# 安装依赖
pip install -r requirements.txt

# 设置大模型环境变量（必须）
export LLM_API_KEY="your-api-key-here"

# 可选：切换模型服务（不配置则默认 DeepSeek）
# export LLM_BASE_URL="https://api.deepseek.com"
# export LLM_MODEL="deepseek-chat"

# 启动服务（绑定 0.0.0.0 以支持局域网访问）
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

打开浏览器访问 http://localhost:8000 或 http://<本机IP>:8000

## 环境变量

| 变量 | 必填 | 默认值 | 说明 |
|------|------|--------|------|
| `LLM_API_KEY` | 是 | — | 大模型 API Key |
| `LLM_BASE_URL` | 否 | `https://api.deepseek.com` | 大模型 API 地址 |
| `LLM_MODEL` | 否 | `deepseek-chat` | 模型名称 |

## 项目结构

```
design_change_demo/
├── backend/
│   ├── main.py            # FastAPI 主入口，路由 + 静态文件服务
│   ├── models.py          # Pydantic 数据模型
│   ├── store.py           # 内存消息存储
│   ├── analyzer.py        # 大模型分析 + 生图逻辑
│   ├── flux.py            # Flux 生图接口封装（t2i / i2i）
│   ├── transcriber.py     # 语音转文字（Whisper）
│   └── requirements.txt
├── frontend/
│   └── index.html         # Vue 3 单页应用
├── docs/                  # 设计文档
└── README.md
```

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/chat/send | 发送文本消息（异步分析） |
| POST | /api/chat/send_voice | 发送语音消息（转写 + 异步分析） |
| GET  | /api/chat/analysis/{message_id} | 查询分析结果（前端轮询） |
| GET  | /api/chat/history?session_id=xxx | 获取会话历史 |
| GET  | /api/images/{session_id}/{filename} | 获取生成的图片 |
| GET  | /api/audio/{session_id}/{filename} | 获取语音文件 |
| GET  | /api/health | 健康检查 |
