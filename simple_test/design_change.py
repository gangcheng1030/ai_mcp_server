import json
from openai import OpenAI

client = OpenAI(
    api_key="sk-52bc8865199a4460bf9885f5ea3eaa98",
    base_url="https://api.deepseek.com",
)

system_prompt = """你是一个设计助手。你的任务是分析用户对话，确定是否需要生成设计图片。只有当设计需求初步确立或设计变更时，才需要生成设计图片。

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


def detect_design_change(user_message: str) -> dict:
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=messages,
        temperature=0,
        response_format={"type": "json_object"},
    )

    return json.loads(response.choices[0].message.content)


if __name__ == "__main__":
    test_cases = [
        "今天我们讨论下挚文新logo的设计。",
        "我觉得新logo使用红色比较好。",
        "我们吃完饭再聊吧",
        "我喜欢象形文字风格",
        "把背景色从蓝色改成绿色",
        "这个方案不错，就这样定了",
        "字体换成微软雅黑吧",
        "明天开会讨论一下进度",
    ]

    for msg in test_cases:
        result = detect_design_change(msg)
        print(f"用户发言: {msg}")
        print(f"是否变更: {result['answer']}")
        print(f"判断理由: {result['reason']}")
        print("-" * 40)
