from __future__ import annotations

import json
import logging
import os
import time

from openai import OpenAI

from models import AnalysisResult, AnalysisStatus, MessageRecord

logger = logging.getLogger(__name__)

DISCARD_THRESHOLD_SECONDS = 5

SYSTEM_PROMPT = """你是一个设计助手。你的任务是分析用户对话，确定是否需要生成设计图片。只有当设计需求初步确立或设计变更时，才需要生成设计图片。

# 输出格式要求:
你的每次回复必须严格以JSON格式输出，包含answer和reason两个字段：
- answer: "Yes" 或 "No"，表示是否需要生成设计图片
- reason: 简要说明判断理由

# 参考示例
1. 今天我们讨论下挚文新logo的设计。
{"answer": "No", "reason": "仅在讨论阶段，尚未确立具体设计需求"}

2. 我觉得新logo使用红色比较好。
{"answer": "Yes", "reason": "明确提出了颜色偏好，属于设计需求确立"}

3. 我们吃完饭再聊吧
{"answer": "No", "reason": "与设计无关的闲聊"}

4. 我喜欢象形文字风格
{"answer": "Yes", "reason": "明确提出了设计风格偏好，属于设计需求确立"}


请开始吧！"""

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        api_key = os.environ.get("DEEPSEEK_API_KEY", "")
        if not api_key:
            raise RuntimeError("DEEPSEEK_API_KEY 环境变量未设置")
        _client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    return _client


def analyze_message(record: MessageRecord) -> None:
    """Synchronous analysis — intended to be run in a background task."""

    elapsed = time.time() - record.timestamp
    if elapsed > DISCARD_THRESHOLD_SECONDS:
        record.status = AnalysisStatus.DISCARDED
        logger.info("消息 %s 已超过 %.1f 秒，丢弃", record.message_id, elapsed)
        return

    try:
        client = _get_client()
        start = time.time()
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": record.content},
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )
        cost_ms = (time.time() - start) * 1000

        raw_content = response.choices[0].message.content
        logger.info(
            "DeepSeek 响应 [%s] %.0fms | %s",
            record.message_id, cost_ms, raw_content,
        )

        result = json.loads(raw_content)
        record.analysis = AnalysisResult(
            answer=result.get("answer", "No"),
            reason=result.get("reason", ""),
        )
        record.status = AnalysisStatus.COMPLETED
    except json.JSONDecodeError:
        logger.exception("大模型返回 JSON 解析失败, message_id=%s", record.message_id)
        record.status = AnalysisStatus.FAILED
    except Exception:
        logger.exception("分析失败, message_id=%s", record.message_id)
        record.status = AnalysisStatus.FAILED
