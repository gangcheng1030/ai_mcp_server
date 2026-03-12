AI 原生泛社交应用 — 系统设计方案

一、可行性分析

结论：完全可行，且时机成熟。

核心论据：





LLM Function Calling 能力已成熟，意图识别准确率高，天然适合"自然语言 -> 结构化操作"的场景



聊天界面极大降低了前端复杂度，MVP 开发周期短



泛社交场景（拼单、求助、活动、交友）的操作本身就适合用自然语言描述

主要挑战与应对：





意图模糊时怎么办？ -> LLM 主动追问澄清，而非猜测执行



复杂浏览场景（如刷帖子）纯聊天体验差？ -> 引入"富消息卡片"，聊天中嵌入可交互的结构化内容



LLM 延迟影响体验？ -> 流式输出 + 乐观 UI + 异步执行



安全/滥用风险？ -> 工具层做硬校验，LLM 只负责解析不负责鉴权

二、系统架构

graph TB
    subgraph frontend [Frontend - Vue3 SPA]
        ChatUI[ChatUI]
        RichCards[RichMessageCards]
        QuickActions[QuickActionChips]
    end

    subgraph gateway [API Gateway]
        WebSocket[WebSocket Server]
        REST[REST API]
    end

    subgraph core [Core Service]
        Orchestrator[AgentOrchestrator]
        ToolRegistry[ToolRegistry]
        ConversationMgr[ConversationManager]
    end

    subgraph tools [Tool Layer - Business Logic]
        ProfileTool[ProfileTool]
        GroupOrderTool[GroupOrderTool]
        HelpRequestTool[HelpRequestTool]
        ActivityTool[ActivityTool]
        MatchTool[MatchTool]
        MessageTool[DirectMessageTool]
        FeedTool[FeedTool]
    end

    subgraph infra [Infrastructure]
        LLM[LLM API]
        PG[(PostgreSQL)]
        Redis[(Redis)]
    end

    ChatUI -->|WebSocket| WebSocket
    ChatUI -->|HTTP| REST
    WebSocket --> Orchestrator
    REST --> Orchestrator
    Orchestrator --> LLM
    Orchestrator --> ConversationMgr
    Orchestrator --> ToolRegistry
    ToolRegistry --> ProfileTool
    ToolRegistry --> GroupOrderTool
    ToolRegistry --> HelpRequestTool
    ToolRegistry --> ActivityTool
    ToolRegistry --> MatchTool
    ToolRegistry --> MessageTool
    ToolRegistry --> FeedTool
    ProfileTool --> PG
    GroupOrderTool --> PG
    HelpRequestTool --> PG
    ActivityTool --> PG
    MatchTool --> PG
    ConversationMgr --> Redis

三、核心交互流程

sequenceDiagram
    participant U as User
    participant F as Frontend
    participant O as Orchestrator
    participant L as LLM
    participant T as ToolExecutor
    participant D as Database

    U->>F: "帮我发个拼饭，今天中午12点，人均30"
    F->>O: WebSocket message
    O->>L: system_prompt + tools_schema + user_msg
    L-->>O: function_call: create_group_order(type=meal, time=12:00, budget=30)
    O->>T: 执行 create_group_order
    T->>D: INSERT group_order
    D-->>T: order_id=123
    T-->>O: 结果: 拼单已创建
    O->>L: tool_result -> 生成自然语言回复
    L-->>O: "拼饭已发布！中午12点，人均30元。已开始为你匹配附近的小伙伴~"
    O-->>F: 流式返回 + 富消息卡片
    F-->>U: 显示回复 + 拼单卡片(含分享/取消按钮)

四、技术栈选型







层级



选型



理由





前端



Vue 3 + TypeScript + Vite



轻量快速，适合聊天界面





后端



Python + FastAPI



LLM 生态最成熟，Function Calling 集成方便





数据库



PostgreSQL



关系型数据 + JSONB 灵活存储





缓存/会话



Redis



对话上下文、在线状态、速率限制





实时通信



WebSocket (FastAPI)



聊天流式输出





LLM



OpenAI 兼容 API (DeepSeek等)



支持 Function Calling





部署



Docker Compose



MVP 阶段一键部署

五、Function Calling 工具体系设计

这是整个系统的核心设计。每个社交功能封装为一个 Tool，LLM 根据用户意图自动选择调用。

5.1 工具清单

用户资料类：





update_profile(field, value) — "我叫小明，95年的，喜欢篮球"



get_my_profile() — "看看我的资料"



upload_avatar(description) — "换个头像"（触发图片上传流程）

拼单类：





create_group_order(type, description, time, location, budget, max_people) — "发个拼饭，明天中午学校食堂"



search_group_orders(type, location, time_range, keyword) — "附近有没有拼车的"



join_group_order(order_id) — "我要加入这个拼单"



cancel_group_order(order_id) — "取消我发的拼饭"

求助/技能交换类：





create_help_request(title, description, reward, urgency) — "谁能帮我修一下电脑，可以请吃饭"



search_help_requests(keyword, category, location) — "看看有没有人需要帮忙搬家"



respond_to_help(request_id, message) — "我可以帮这个忙"

活动类：





create_activity(title, type, time, location, max_people, description) — "周末组个羽毛球局"



search_activities(type, time_range, location) — "这周末有什么运动活动"



join_activity(activity_id) — "报名这个活动"

交友/匹配类：





find_matches(preferences) — "帮我推荐几个聊得来的人"



view_profile(user_id) — "看看这个人的资料"



send_friend_request(user_id, message) — "想认识一下这个人"

信息流类：





get_feed(filter) — "看看最近大家都在干嘛"



get_notifications() — "有什么新消息吗"

5.2 System Prompt 设计要点

SYSTEM_PROMPT = """你是「拼友」的 AI 助手，一个泛社交平台的智能管家。

## 你的职责
- 理解用户的社交需求，调用合适的工具完成操作
- 当信息不完整时，友好地追问缺失信息（不要猜测）
- 以自然、亲切的语气回复，像朋友聊天一样

## 关键原则
1. 涉及「发布/加入/取消」等操作前，先向用户确认关键信息
2. 搜索结果以简洁摘要呈现，不要罗列原始数据
3. 如果用户意图模糊，给出 2-3 个可能的选项让用户选择
4. 不要编造不存在的数据，如果查不到结果就如实告知
5. 隐私敏感信息（手机号等）不通过聊天明文展示
"""

六、数据模型（核心表）

-- 用户
users: id, nickname, avatar, gender, birth_year, bio,
       interests(jsonb), location, created_at

-- AI对话历史
conversations: id, user_id, role, content,
               tool_calls(jsonb), created_at

-- 拼单
group_orders: id, creator_id, type, description, time,
              location, budget, max_people, current_people,
              status, created_at

-- 求助
help_requests: id, creator_id, title, description,
               category, reward, urgency, status, created_at

-- 活动
activities: id, creator_id, title, type, time, location,
            max_people, current_people, description,
            status, created_at

-- 用户关系
relationships: id, user_a_id, user_b_id, type, status, created_at

-- 通知
notifications: id, user_id, type, content(jsonb),
               is_read, created_at

七、前端 UX 设计要点

核心原则：聊天为主，卡片为辅，按钮兜底





主界面：全屏聊天框，顶部极简导航（仅 logo + 头像）



富消息卡片：拼单/活动/求助等结果以卡片形式展示在聊天流中，卡片内有快捷操作按钮



快捷引导：首次使用或空闲时，底部显示建议芯片（"发个拼饭"、"找人帮忙"、"推荐朋友"）



流式输出：LLM 回复逐字显示，工具调用时显示"正在为你查找..."等状态



确认交互：关键操作（发布、加入）先展示确认卡片，用户点击确认后才真正执行

八、项目目录结构

ai_native_general_social/
├── backend/
│   ├── main.py                 # FastAPI 入口 + WebSocket
│   ├── config.py               # 配置管理
│   ├── orchestrator.py         # Agent 编排核心
│   ├── tools/                  # 工具层（每个文件一类工具）
│   │   ├── __init__.py
│   │   ├── registry.py         # 工具注册中心
│   │   ├── profile.py
│   │   ├── group_order.py
│   │   ├── help_request.py
│   │   ├── activity.py
│   │   ├── match.py
│   │   └── feed.py
│   ├── models/                 # SQLAlchemy ORM 模型
│   │   ├── __init__.py
│   │   ├── user.py
│   │   ├── group_order.py
│   │   ├── help_request.py
│   │   ├── activity.py
│   │   └── notification.py
│   ├── schemas/                # Pydantic 请求/响应模型
│   ├── db.py                   # 数据库连接
│   └── requirements.txt
├── frontend/
│   ├── index.html
│   ├── package.json
│   └── src/
│       ├── App.vue
│       ├── main.ts
│       ├── components/
│       │   ├── ChatWindow.vue      # 聊天主窗口
│       │   ├── MessageBubble.vue   # 消息气泡
│       │   ├── RichCard.vue        # 富消息卡片
│       │   ├── QuickChips.vue      # 快捷建议
│       │   └── ConfirmDialog.vue   # 确认对话框
│       ├── composables/
│       │   └── useWebSocket.ts     # WebSocket hook
│       └── types/
│           └── message.ts
├── docker-compose.yml
└── README.md

九、MVP 范围与迭代计划

Phase 1 — 骨架搭建（本次实现）：
搭建完整的前后端骨架，实现 Agent Orchestrator + 1-2 个工具，跑通"自然语言 -> 意图解析 -> 执行 -> 回复"全链路。

Phase 2 — 功能扩展：
补全所有工具（拼单/求助/活动/交友），完善富消息卡片。

Phase 3 — 社交增强：
用户间私聊、通知推送、匹配算法、地理位置。

Phase 4 — 生产就绪：
鉴权体系、内容审核、速率限制、日志监控、移动端适配。