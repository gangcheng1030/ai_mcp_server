# 设计图片生成判断 Demo

基于 DeepSeek 大模型判断用户发言是否需要生成设计图片。

## 技术栈

- 后端: Python / FastAPI
- 前端: Vue 3 (CDN, 无需构建)
- 大模型: DeepSeek (deepseek-chat)

## 快速启动

```bash
cd design_change_demo/backend

# 安装依赖
pip install -r requirements.txt

# 设置 DeepSeek API Key
export DEEPSEEK_API_KEY="your-api-key-here"

# 启动服务（绑定 0.0.0.0 以支持局域网访问）
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

打开浏览器访问 http://localhost:8000 或 http://<本机IP>:8000

## 项目结构

```
design_change_demo/
├── backend/
│   ├── main.py            # FastAPI 主入口，路由 + 静态文件服务
│   ├── models.py          # Pydantic 数据模型
│   ├── store.py           # 内存消息存储
│   ├── analyzer.py        # DeepSeek 异步分析逻辑
│   └── requirements.txt
├── frontend/
│   └── index.html         # Vue 3 单页应用
├── docs/                  # 设计文档
└── README.md
```

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/chat/send | 发送消息（立即返回，异步分析） |
| GET  | /api/chat/analysis/{message_id} | 查询分析结果（前端轮询） |
| GET  | /api/chat/history?session_id=xxx | 获取会话历史 |
| GET  | /api/health | 健康检查 |
