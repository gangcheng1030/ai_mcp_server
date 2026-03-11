from __future__ import annotations

import json
import logging
import os
import re
import time

from openai import OpenAI

from models import AnalysisResult, AnalysisStatus, MessageRecord
from store import store
from flux import t2i_generate, i2i_generate
from transcriber import transcribe

logger = logging.getLogger(__name__)

DISCARD_THRESHOLD_SECONDS = 10

SYSTEM_PROMPT_TEMPLATE = """你是一个设计助手。你的任务是分析用户对话，确定是否需要生成设计图片。当用户提出设计请求时，answer 应为 "Yes"。设计请求包括但不限于：要求创作或设计某样东西（如"做个logo""设计一张海报""画一个图标"），指定具体设计属性（如颜色、字体、风格、布局、尺寸、形状、内容等），或对已有设计进行修改。仅当消息是与设计完全无关的闲聊、问候，或违反规则时，answer 才为 "No"。

# 输出格式要求:
你的每次回复必须严格以JSON格式输出，包含以下字段：
- answer: "Yes" 或 "No"，表示是否需要生成设计图片
- reason: 简要说明判断理由
- overthrow: true 或 false，用户是否想否定并废弃之前的设计方向（详见规则 1）
- referenced_image: 用户点名引用的图片标签（如"图2"），未明确指定时为 null
- summary: 当 answer 为 "Yes" 时，提供用于生图的设计描述（具体总结方式见规则 7）。当 answer 为 "No" 时为 null
- suggestion: 当 answer 为 "Yes" 时，对 summary 作为生图 prompt 的改善建议（详见规则 8）。当 answer 为 "No" 时为 null
- suggestion_prompts: 当 answer 为 "Yes" 时，基于 summary 按设计维度给出优化建议（详见规则 8）。当 answer 为 "No" 时为 null
- rule_violated: true 或 false，当消息违反图片存在性规则（规则 3）或单图片引用规则（规则 4）时为 true，否则为 false

# 规则
1. overthrow 判断：当用户明确否定之前的设计方向、想要废弃已有方案时为 true，否则为 false。典型表述："推翻之前的设计""不要之前的方案了""之前的全部作废""从零开始重新设计"。核心语义是对设计方向本身（如颜色、风格、布局等决策）的否定。
2. referenced_image 判断：当用户说"在图2的基础上修改"时返回"图2"；未明确指定时返回 null。
3. 图片存在性规则：如果 referenced_image 不在当前已有图片列表中，则强制 answer="No"，reason 说明该图片不存在。
4. 单图片引用规则：最多只能引用 1 张图片。如果用户在同一条消息中引用了超过 1 张图片（如"结合图1和图3"），则强制 answer="No"，reason 说明每次只能引用一张图片。
5. 纯推翻无新需求规则：如果用户仅表达废弃之前方案的意图（overthrow=true），但没有同时提出任何具体的新设计需求或变更，则 answer="No"，reason 说明仅推翻未提出新需求。
6. 再设计规则：用户对当前设计方向没有异议，但对生成的图片效果不满意，希望按同样的设计要求重新生成一张。此时 answer="Yes"，overthrow=false。典型表述："再来一张""再设计一版""这张不好看，重新生成""换一版试试"。
   推翻与再设计的核心区分：
   - 推翻（overthrow=true）：否定的是设计方向（颜色、风格、布局等决策），用户不想沿用之前的设计思路
   - 再设计（overthrow=false）：否定的是生成效果（构图、细节、美观度等），用户认可设计方向但对当前这张图不满意
7. summary 总结规则：当 answer 为 "Yes" 时，根据场景分三种情况：
   a) referenced_image 为 null 且非再设计（文生图场景）：对下方"历史设计需求上下文"中与设计相关的内容进行语义总结，忽略其中与设计无关的闲聊、问候、流程性讨论等。总结时必须消除语义重复：如果多条消息重复提到相同的设计要素（如多次提到"设计一个logo"、多次提到目标用户群体、多次提到同一风格），只保留一次，避免 summary 中出现冗余描述。如果上下文中包含问答形式的对话（如"喜欢哪种风格？""极简"），必须将其转换为陈述性描述（如"风格采用极简风格"），summary 中不应出现疑问句或零散的回答片段。如果存在冲突（如先说"背景色为黄色"后说"背景色改为绿色"），以后者为准进行合并。summary 应是一段精炼、无冗余、全部为陈述句的、可直接用于生成图片的设计描述。
   b) referenced_image 不为 null（图生图场景）：仅总结当前消息中的修改意图，去除图片引用表述（如"在图2的基础上"、"基于图3"等）。summary 应是纯粹的修改描述，不包含对图片的引用。
   c) 再设计场景：对历史设计需求上下文中与设计相关的内容进行语义总结（同 a），消除语义重复并将问答转为陈述句，忽略与设计无关的内容，且 summary 中不应包含"再设计""再来一张""重新生成"等指令性表述，只保留实际的设计需求描述。
8. suggestion 与 suggestion_prompts 规则：当 answer 为 "Yes" 时：
   a) suggestion：分析 summary 作为生图 prompt 的完整性和质量，给出 1-3 条改善建议，以分号分隔。建议应针对缺失的关键信息（如尺寸、风格、背景等）、模糊的描述、可补充的细节（如光影、质感、构图等）。
   b) suggestion_prompts：基于 summary 中缺失或可改进的设计维度，生成约 3 个维度的优化建议。要求：
      - 每个维度聚焦一个具体设计方面（如风格、配色、光影、材质、构图、字体等），以引导性问题呈现
      - 每个维度下列出 3-5 个具体可选项，每个选项是一个简短的描述词或短语，可直接用于优化生图 prompt
      - 不同维度之间不应重叠（如不要同时出现"配色方案"和"颜色风格"两个维度）
      - 返回格式为 JSON 数组，每个元素包含 question 和 options 两个字段：
        [{"question": "哪种风格比较好？", "options": ["扁平化", "3D立体", "极简", "复古", "赛博朋克"]}, ...]
   当 answer 为 "No" 时，suggestion 和 suggestion_prompts 均为 null。

# 参考示例
1. 今天我们讨论下挚文新logo的设计。
{"answer": "No", "reason": "仅在讨论阶段，尚未确立具体设计需求", "overthrow": false, "referenced_image": null, "summary": null, "suggestion": null, "suggestion_prompts": null, "rule_violated": false}

2. 我觉得新logo使用红色比较好。
{"answer": "Yes", "reason": "明确提出了颜色偏好，属于设计需求确立", "overthrow": false, "referenced_image": null, "summary": "设计一个红色的新logo", "suggestion": "建议补充logo的风格（如扁平化、3D立体等）、背景色以及文字内容", "suggestion_prompts": [{"question": "哪种风格比较好？", "options": ["扁平化", "3D立体", "极简", "复古"]}, {"question": "你喜欢哪种背景？", "options": ["白色背景", "深色背景", "透明背景", "渐变背景"]}, {"question": "要加什么细节？", "options": ["品牌首字母文字", "渐变光泽效果", "阴影立体感", "纹理质感"]}], "rule_violated": false}

3. 不要之前的方案了，重新设计一个蓝色logo。
{"answer": "Yes", "reason": "推翻之前方案并提出新需求", "overthrow": true, "referenced_image": null, "summary": "设计一个蓝色的logo", "suggestion": "建议补充logo的具体样式、字体风格以及期望的整体视觉效果", "suggestion_prompts": [{"question": "哪种风格比较好？", "options": ["科技感", "商务简约", "水彩手绘", "复古"]}, {"question": "蓝色深浅偏好？", "options": ["深蓝色", "天蓝色", "蓝色渐变", "藏青色"]}, {"question": "字体风格？", "options": ["无衬线字体", "衬线字体", "手写体", "等宽字体"]}], "rule_violated": false}

4. 在图2的基础上把字体改大一些。
{"answer": "Yes", "reason": "基于已有图片进行修改", "overthrow": false, "referenced_image": "图2", "summary": "把字体改大一些", "suggestion": "可指定字体放大的程度（如放大到多少号、放大多少倍），以便更精确地调整", "suggestion_prompts": [{"question": "放大多少？", "options": ["1.5倍", "2倍", "2.5倍"]}, {"question": "字重调整？", "options": ["保持原样", "加粗", "适度加粗"]}, {"question": "字间距？", "options": ["保持原样", "适当增加", "紧凑排列"]}], "rule_violated": false}

5. 结合图1和图3的风格。
{"answer": "No", "reason": "每次只能引用一张图片，不支持同时引用多张", "overthrow": false, "referenced_image": null, "summary": null, "suggestion": null, "suggestion_prompts": null, "rule_violated": true}

6. 参考图1，把logo颜色改为红色并加上阴影效果。
{"answer": "Yes", "reason": "基于已有图片进行修改", "overthrow": false, "referenced_image": "图1", "summary": "把logo颜色改为红色并加上阴影效果", "suggestion": "可补充阴影的方向、颜色和模糊程度等细节", "suggestion_prompts": [{"question": "红色色调偏好？", "options": ["正红色", "鲜红色", "暗红色", "橙红色"]}, {"question": "阴影方向？", "options": ["右下方45度", "底部扩散", "四周均匀"]}, {"question": "阴影效果？", "options": ["深红色投影", "黑色半透明阴影", "内阴影立体感", "淡灰色投影"]}], "rule_violated": false}

7. 这张不太好看，再来一张吧。
{"answer": "Yes", "reason": "用户对生成效果不满意，要求按现有设计方向重新生成", "overthrow": false, "referenced_image": null, "summary": "设计一个红色的圆形logo", "suggestion": "建议补充更多视觉细节（如纹理、光影效果），有助于提升生成质量", "suggestion_prompts": [{"question": "想要什么质感？", "options": ["噪点纹理", "金属质感", "磨砂质感", "玻璃质感"]}, {"question": "光影效果？", "options": ["环形光影", "高光反射", "柔和渐变", "霓虹发光"]}, {"question": "背景偏好？", "options": ["白色背景", "深灰色背景", "透明背景", "渐变背景"]}], "rule_violated": false}

8. 之前的方案不行，全部推翻。
{"answer": "No", "reason": "用户否定了之前的设计方向，但未提出新的设计需求", "overthrow": true, "referenced_image": null, "summary": null, "suggestion": null, "suggestion_prompts": null, "rule_violated": false}

9. 在图5的基础上修改背景色。（假设图5不存在）
{"answer": "No", "reason": "图5不在当前已有图片列表中", "overthrow": false, "referenced_image": "图5", "summary": null, "suggestion": null, "suggestion_prompts": null, "rule_violated": true}

请开始吧！

# 当前已有图片
{image_list}

# 历史设计需求上下文
以下是本次会话中的讨论（按时间顺序），当前消息也包含在内。注意：其中可能包含与设计无关的闲聊或讨论，总结 summary 时请仅提取与设计相关的信息。
{context_messages}"""

LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com")
LLM_MODEL = os.environ.get("LLM_MODEL", "deepseek-chat")

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        if not LLM_API_KEY:
            raise RuntimeError("LLM_API_KEY 环境变量未设置")
        _client = OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)
    return _client


def _join_prompts(texts: list[str]) -> str:
    """Join prompt texts with Chinese period, avoiding double periods."""
    parts: list[str] = []
    for t in texts:
        t = t.strip()
        if t:
            if t.endswith("\u3002") or t.endswith("."):
                parts.append(t)
            else:
                parts.append(t + "\u3002")
    return "".join(parts)


def analyze_message(record: MessageRecord, session_id: str) -> None:
    """Synchronous analysis + optional image generation."""

    elapsed = time.time() - record.timestamp
    if elapsed > DISCARD_THRESHOLD_SECONDS:
        record.status = AnalysisStatus.DISCARDED
        logger.info("消息 %s 已超过 %.1f 秒，丢弃", record.message_id, elapsed)
        return

    # ── Step 1: Collect context & call DeepSeek ───────────────
    try:
        client = _get_client()

        context_texts = store.get_context_messages(session_id)
        context_texts.append(record.content)
        context_str = _join_prompts(context_texts)

        image_list_text = store.get_image_list_for_prompt(session_id)
        system_prompt = (
            SYSTEM_PROMPT_TEMPLATE
            .replace("{image_list}", image_list_text)
            .replace("{context_messages}", context_str)
        )

        start = time.time()
        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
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
            overthrow=result.get("overthrow", False),
            referenced_image=result.get("referenced_image"),
            summary=result.get("summary"),
            suggestion=result.get("suggestion"),
            suggestion_prompts=result.get("suggestion_prompts"),
            rule_violated=result.get("rule_violated", False),
        )

    except json.JSONDecodeError:
        logger.exception("大模型返回 JSON 解析失败, message_id=%s", record.message_id)
        record.status = AnalysisStatus.FAILED
        return
    except Exception:
        logger.exception("分析失败, message_id=%s", record.message_id)
        record.status = AnalysisStatus.FAILED
        return

    # ── Overthrow processing (regardless of answer) ────────────
    if record.analysis.overthrow:
        store.mark_overthrow(session_id, record.message_id)
        logger.info("消息 %s: overthrow=true, last_overthrow_index 已更新", record.message_id)

    # ── Branch on answer ───────────────────────────────────────
    if record.analysis.answer != "Yes":
        record.status = AnalysisStatus.COMPLETED
        return

    # answer == Yes → enter image generation
    record.status = AnalysisStatus.GENERATING

    # ── Step 2: Image generation (under session gen_lock) ──────
    gen_lock = store.get_gen_lock(session_id)
    with gen_lock:
        try:
            analysis = record.analysis
            prompt = analysis.summary
            if not prompt:
                logger.warning("消息 %s: summary 为空，回退使用 record.content", record.message_id)
                prompt = record.content

            mode = "t2i"
            ref_path: str | None = None

            if analysis.referenced_image:
                found = store.get_image_by_label(session_id, analysis.referenced_image)
                if found:
                    mode = "i2i"
                    ref_path = found
                else:
                    logger.warning(
                        "消息 %s: referenced_image=%s 不存在，降级为 t2i",
                        record.message_id, analysis.referenced_image,
                    )

            label = store.next_image_label(session_id)
            n = re.search(r"\d+", label)
            img_num = n.group() if n else "1"
            output_path = os.path.join("outputs", session_id, f"img_{img_num}.png")
            os.makedirs(os.path.dirname(output_path), exist_ok=True)

            logger.info(
                "消息 %s: 开始生图 mode=%s, ref_path=%s, prompt=%s, label=%s",
                record.message_id, mode, ref_path, prompt[:80], label,
            )

            if mode == "t2i":
                t2i_generate(prompt, output_path)
            else:
                i2i_generate(image=ref_path, prompt=prompt, output_path=output_path)

            if mode == "i2i" and analysis.referenced_image:
                ref_msg = store.get_image_message_by_label(
                    session_id, analysis.referenced_image
                )
                if ref_msg and ref_msg.accumulated_summary:
                    record.accumulated_summary = _join_prompts(
                        [ref_msg.accumulated_summary, prompt]
                    )
                else:
                    record.accumulated_summary = prompt
            else:
                record.accumulated_summary = prompt

            record.image_path = output_path
            record.gen_mode = mode
            record.image_label = label
            record.status = AnalysisStatus.COMPLETED
            store.add_image(session_id, {
                "label": label,
                "path": output_path,
                "message_id": record.message_id,
            })
            logger.info("消息 %s: 生图完成 %s -> %s", record.message_id, mode, output_path)

        except Exception:
            logger.exception("生图失败, message_id=%s", record.message_id)
            record.status = AnalysisStatus.FAILED
            record.image_error = "图片生成失败，请稍后重试"


def process_voice_message(record: MessageRecord, session_id: str) -> None:
    """语音消息处理入口：转写 → 分析。"""
    try:
        text = transcribe(record.audio_path)
    except Exception:
        logger.exception("语音转写失败, message_id=%s", record.message_id)
        record.status = AnalysisStatus.FAILED
        record.image_error = "语音转写失败"
        return

    if not text:
        logger.info("消息 %s: 转写结果为空，直接结束", record.message_id)
        record.transcript = ""
        record.status = AnalysisStatus.COMPLETED
        return

    record.transcript = text
    record.content = text
    record.timestamp = time.time()
    record.status = AnalysisStatus.PENDING

    analyze_message(record, session_id)
