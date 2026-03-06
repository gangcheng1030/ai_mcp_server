# 设计图片生成判断 Demo - API 设计文档

## 1. 概述
### 1.1 基础信息
- 框架: FastAPI
- 基础路径: `/api`
- 数据格式: JSON

### 1.2 通用响应结构
- code: 状态码
- message: 提示信息
- data: 响应数据

## 2. 接口列表

### 2.1 发送消息
- 路径: `POST /api/chat/send`
- 说明: 接收用户消息，立即返回 message_id。后端在后台异步启动大模型分析任务。
- 请求参数
  - session_id: 会话标识（必填，由前端生成）
  - message: 用户消息内容
- 响应字段
  - message_id: 消息 ID（后端生成）
  - content: 用户消息
  - timestamp: 时间戳

### 2.2 查询分析结果
- 路径: `GET /api/chat/analysis/{message_id}`
- 说明: 前端轮询此接口获取指定消息的分析结果。
- 请求参数
  - message_id: 消息 ID（路径参数）
- 响应字段
  - status: 分析状态（pending = 分析中 / completed = 已完成 / discarded = 已丢弃 / failed = 失败）
  - analysis: 分析结果对象（仅 status=completed 时存在）
    - answer: Yes/No（是否需要生成设计图片）
    - reason: 判断理由

### 2.3 获取历史消息
- 路径: `GET /api/chat/history`
- 说明: 获取指定会话的全部消息及其当前分析状态。Demo 级别无需分页，内存存储全量返回。
- 请求参数
  - session_id: 会话标识（必填）
- 响应字段
  - messages: 消息列表，每条包含 message_id、content、timestamp、status、analysis（如有）

### 2.4 健康检查
- 路径: `GET /api/health`
- 响应字段
  - status: 服务状态

## 3. 错误码定义
### 3.1 通用错误码
### 3.2 业务错误码

## 4. 跨域配置
### 4.1 CORS 策略
