# 09 上下文优化与 Prompt 建议

## 1. 需求概述

对现有 DeepSeek 分析流程进行三项优化：

1. **放宽 context_messages 纳入条件**：现有 `context_messages` 仅包含 `answer=Yes` 且 `referenced_image=null` 的消息。实际上很多消息虽然 `answer=No`（如"我觉得背景用白色，但还没定""logo 风格偏简约一些"），其内容与设计相关，应纳入上下文以便 summary 时能体现这些信息。改为：不再判断 `answer=Yes`，只要已分析且 `referenced_image=null` 且未违反规则（`rule_violated=false`）的消息均纳入。
2. **Prompt 改善建议**：当 `answer=Yes` 时，大模型在生成 summary 后额外返回 `suggestion` 字段，分析 summary 作为生图 prompt 有哪些不足，提示用户如何改善以获得更高质量的图片。
3. **上下文起点优化**：当推翻之后有新生成的图片时，`context_messages` 应从最后一次生成图片的 summary 开始（而非从推翻点开始回溯所有消息），避免上下文累积过多历史导致语义偏移。

## 2. 现状分析

### 2.1 当前 `get_context_messages` 逻辑（store.py 第 89-100 行）

```python
def get_context_messages(self, session_id: str) -> list[str]:
    with self._lock:
        sess = self._get_session(session_id)
        result: list[str] = []
        for msg in sess.messages[sess.last_overthrow_index:]:
            if (
                msg.analysis is not None
                and msg.analysis.answer == "Yes"
                and msg.analysis.referenced_image is None
            ):
                result.append(msg.content)
        return result
```

**问题一**：`answer == "Yes"` 过滤导致与设计相关但未触发生图的消息（如偏好讨论、约束条件）被丢弃，summary 无法体现这些信息。

**问题二**：场景——生成图1 → 生成图2 → 基于图1生成图3 → 用户发新消息。此时 `context_messages` 从 `last_overthrow_index`（第 0 条）开始收集，包含图1和图2的上下文。但用户的意图更可能是基于图3（最新生成的图片）继续讨论，上下文应从图3的 summary 开始。

### 2.2 当前 LLM 输出字段（models.py AnalysisResult）

```python
class AnalysisResult(BaseModel):
    answer: str
    reason: str
    overthrow: bool = False
    referenced_image: Optional[str] = None
    summary: Optional[str] = None
```

缺少 `suggestion` 和 `rule_violated` 字段。

## 3. 变更方案

### 3.1 models.py — AnalysisResult 新增字段

```python
class AnalysisResult(BaseModel):
    answer: str
    reason: str
    overthrow: bool = False
    referenced_image: Optional[str] = None
    summary: Optional[str] = None
    suggestion: Optional[str] = None      # 新增
    rule_violated: bool = False           # 新增
```

- `suggestion`：当 `answer=Yes` 时，大模型对 summary 作为设计 prompt 的改善建议。`answer=No` 时为 `null`。
- `rule_violated`：当消息违反了图片存在性规则（规则 3）或单图片引用规则（规则 4）时为 `true`，否则为 `false`。违反规则的消息不应进入后续的 `context_messages`。

### 3.2 store.py — get_context_messages 逻辑重构

#### 3.2.1 放宽过滤条件

将筛选条件从 `analysis.answer == "Yes" and analysis.referenced_image is None` 改为 `analysis is not None and analysis.referenced_image is None and not analysis.rule_violated`。这样"我觉得背景用白色"（answer=No）、"字体用宋体"（answer=No）等消息也会进入上下文，而违反规则的消息（如引用不存在的图片、同时引用多张图片）会被排除。

#### 3.2.2 以最后生成图片的 summary 为上下文起点

新逻辑：

```python
def get_context_messages(self, session_id: str) -> list[str]:
    with self._lock:
        sess = self._get_session(session_id)
        msgs = sess.messages[sess.last_overthrow_index:]

        # 找到最后一条生成了图片的消息（从后往前扫描）
        last_img_idx = -1
        for i in range(len(msgs) - 1, -1, -1):
            if msgs[i].image_path is not None:
                last_img_idx = i
                break

        result: list[str] = []
        if last_img_idx >= 0:
            # 以最后一次生成图片的 summary 作为起点
            img_msg = msgs[last_img_idx]
            if img_msg.analysis is not None and img_msg.analysis.summary:
                result.append(img_msg.analysis.summary)
            # 收集该图片之后的消息（排除 referenced_image 和 rule_violated）
            for msg in msgs[last_img_idx + 1:]:
                if (
                    msg.analysis is not None
                    and msg.analysis.referenced_image is None
                    and not msg.analysis.rule_violated
                ):
                    result.append(msg.content)
        else:
            # 没有生成过图片，收集所有消息（排除 referenced_image 和 rule_violated）
            for msg in msgs:
                if (
                    msg.analysis is not None
                    and msg.analysis.referenced_image is None
                    and not msg.analysis.rule_violated
                ):
                    result.append(msg.content)

        return result
```

#### 3.2.3 逻辑说明

```
推翻之后有生成过图片？
├─ Yes → 起点 = 最后一次生成图片的 summary
│         后续 = 该图片之后的已分析消息（排除 referenced_image、排除 rule_violated）
│
└─ No  → 从 last_overthrow_index 起收集所有已分析消息（排除 referenced_image、排除 rule_violated）
```

**为何排除 `referenced_image` 不为空的消息**：这类消息（如"在图2基础上改大字体"）的修改意图已体现在其对应图片的 summary 中。若该图片恰好是"最后生成的图片"，其 summary 已作为起点；若不是最后一张，该修改方向已被后续图片覆盖。

**场景验证**：

| 场景 | 消息序列 | last_img_idx | context_messages |
|---|---|---|---|
| 生成图1 → 生成图2 → 基于图1生成图3 → 用户说"加个阴影" | msg0(图1), msg1(图2), msg2(图3), msg3 | 2 (msg2) | [图3的summary, "加个阴影"] |
| 生成图1 → 用户说"背景用白色" → 用户说"字体大一些" | msg0(图1), msg1, msg2 | 0 (msg0) | [图1的summary, "背景用白色", "字体大一些"] |
| 推翻 → 用户说"做个蓝色logo" | msg0(推翻), msg1 | -1 | ["之前的方案不行，全部推翻", "做个蓝色logo"]（注：推翻消息虽被纳入，但 LLM 在 summary 时会忽略非设计内容） |
| 无历史 → 用户说"设计个红色logo" | msg0 | -1 | ["设计个红色logo"]（注：当前消息在 analyzer.py 中追加） |

### 3.3 analyzer.py — SYSTEM_PROMPT 变更

#### 3.3.1 输出格式新增字段

在"输出格式要求"中增加：

```
- suggestion: 当 answer 为 "Yes" 时，对 summary 作为生图 prompt 的改善建议（详见规则 8）。当 answer 为 "No" 时为 null
- rule_violated: true 或 false，当消息违反图片存在性规则（规则 3）或单图片引用规则（规则 4）时为 true，否则为 false
```

#### 3.3.2 修改规则 7：summary 总结时过滤无关内容

由于 `context_messages` 不再按 `answer=Yes` 过滤，上下文中可能包含与设计无关的消息（如闲聊、流程讨论）。需要在规则 7 中明确要求 summary 时忽略这些内容。

将规则 7 的 a) 和 c) 场景增加过滤说明：

```
7. summary 总结规则：当 answer 为 "Yes" 时，根据场景分三种情况：
   a) referenced_image 为 null 且非再设计（文生图场景）：对下方"历史设计需求上下文"中与设计相关的内容进行语义总结，忽略其中与设计无关的闲聊、问候、流程性讨论等。如果存在冲突（如先说"背景色为黄色"后说"背景色改为绿色"），以后者为准进行合并。summary 应是一段完整的、可直接用于生成图片的设计描述。
   b) referenced_image 不为 null（图生图场景）：仅总结当前消息中的修改意图，去除图片引用表述（如"在图2的基础上"、"基于图3"等）。summary 应是纯粹的修改描述，不包含对图片的引用。
   c) 再设计场景：对历史设计需求上下文中与设计相关的内容进行语义总结（同 a），忽略与设计无关的内容，且 summary 中不应包含"再设计""再来一张""重新生成"等指令性表述，只保留实际的设计需求描述。
```

#### 3.3.3 新增规则 8：suggestion 生成

```
8. suggestion 规则：当 answer 为 "Yes" 时，分析 summary 作为生图 prompt 的完整性和质量，给出改善建议。建议应针对以下方面：
   - 缺失的关键信息（如未指定尺寸、风格、背景等）
   - 模糊的描述（如"好看的"可细化为具体风格）
   - 可补充的细节（如光影、质感、构图等）
   建议应简洁实用，1-3 条，以分号分隔。当 answer 为 "No" 时为 null。
```

#### 3.3.4 更新"历史设计需求上下文"区域说明

将描述从"已确立的设计需求"改为范围更广的表述，并提示其中可能包含无关内容：

```
# 历史设计需求上下文
以下是本次会话中的讨论（按时间顺序），当前消息也包含在内。注意：其中可能包含与设计无关的闲聊或讨论，总结 summary 时请仅提取与设计相关的信息。
{context_messages}
```

#### 3.3.5 更新参考示例

所有示例增加 `suggestion` 和 `rule_violated` 字段：

```
1. 今天我们讨论下挚文新logo的设计。
{"answer": "No", "reason": "仅在讨论阶段，尚未确立具体设计需求", "overthrow": false, "referenced_image": null, "summary": null, "suggestion": null, "rule_violated": false}

2. 我觉得新logo使用红色比较好。
{"answer": "Yes", "reason": "明确提出了颜色偏好，属于设计需求确立", "overthrow": false, "referenced_image": null, "summary": "设计一个红色的新logo", "suggestion": "建议补充logo的风格（如扁平化、3D立体等）、背景色以及文字内容", "rule_violated": false}

3. 不要之前的方案了，重新设计一个蓝色logo。
{"answer": "Yes", "reason": "推翻之前方案并提出新需求", "overthrow": true, "referenced_image": null, "summary": "设计一个蓝色的logo", "suggestion": "建议补充logo的具体样式、字体风格以及期望的整体视觉效果", "rule_violated": false}

4. 在图2的基础上把字体改大一些。
{"answer": "Yes", "reason": "基于已有图片进行修改", "overthrow": false, "referenced_image": "图2", "summary": "把字体改大一些", "suggestion": "可指定字体放大的程度（如放大到多少号、放大多少倍），以便更精确地调整", "rule_violated": false}

5. 结合图1和图3的风格。
{"answer": "No", "reason": "每次只能引用一张图片，不支持同时引用多张", "overthrow": false, "referenced_image": null, "summary": null, "suggestion": null, "rule_violated": true}

6. 参考图1，把logo颜色改为红色并加上阴影效果。
{"answer": "Yes", "reason": "基于已有图片进行修改", "overthrow": false, "referenced_image": "图1", "summary": "把logo颜色改为红色并加上阴影效果", "suggestion": "可补充阴影的方向、颜色和模糊程度等细节", "rule_violated": false}

7. 这张不太好看，再来一张吧。
{"answer": "Yes", "reason": "用户对生成效果不满意，要求按现有设计方向重新生成", "overthrow": false, "referenced_image": null, "summary": "设计一个红色的圆形logo", "suggestion": "建议补充更多视觉细节（如纹理、光影效果），有助于提升生成质量", "rule_violated": false}

8. 之前的方案不行，全部推翻。
{"answer": "No", "reason": "用户否定了之前的设计方向，但未提出新的设计需求", "overthrow": true, "referenced_image": null, "summary": null, "suggestion": null, "rule_violated": false}

9. 在图5的基础上修改背景色。（假设图5不存在）
{"answer": "No", "reason": "图5不在当前已有图片列表中", "overthrow": false, "referenced_image": "图5", "summary": null, "suggestion": null, "rule_violated": true}
```

#### 3.3.6 analyze_message 代码变更

解析 LLM 返回时增加 `suggestion` 和 `rule_violated`：

```python
record.analysis = AnalysisResult(
    answer=result.get("answer", "No"),
    reason=result.get("reason", ""),
    overthrow=result.get("overthrow", False),
    referenced_image=result.get("referenced_image"),
    summary=result.get("summary"),
    suggestion=result.get("suggestion"),           # 新增
    rule_violated=result.get("rule_violated", False),  # 新增
)
```

### 3.4 main.py — 无需修改

`_build_message_data` 中通过 `m.analysis.model_dump()` 序列化 `AnalysisResult`，新增的 `suggestion` 和 `rule_violated` 字段会自动包含。轮询 API 的 `data["analysis"] = record.analysis.model_dump()` 同理。

### 3.5 frontend/index.html — 展示 suggestion

#### 3.5.1 新增 CSS

```css
.card-suggestion {
  margin-top: 8px;
  padding: 8px 12px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 8px;
  font-size: 13px;
  color: #92400e;
  line-height: 1.5;
}
```

#### 3.5.2 模板变更

在 `generating` 和 `completed` 模板中，summary 下方增加 suggestion 展示：

**generating 模板**（在 summary div 之后、"图片生成中" div 之前）：

```html
<div v-if="msg.analysis && msg.analysis.suggestion" class="card-suggestion">
  改善建议: {{ msg.analysis.suggestion }}
</div>
```

**completed 模板**（在 summary div 之后、image div 之前）：

```html
<div v-if="msg.analysis.suggestion" class="card-suggestion">
  改善建议: {{ msg.analysis.suggestion }}
</div>
```

## 4. 文件变更清单

| 文件 | 操作 | 说明 |
|---|---|---|
| `backend/models.py` | 修改 | `AnalysisResult` 增加 `suggestion`、`rule_violated` 字段 |
| `backend/store.py` | 修改 | `get_context_messages` 重构：移除 `answer=Yes` 过滤、增加 `rule_violated` 过滤、以最后生成图片的 summary 为起点 |
| `backend/analyzer.py` | 修改 | SYSTEM_PROMPT 增加 `suggestion` 和 `rule_violated` 输出格式和规则、更新示例、更新上下文区域说明、解析 LLM 返回时增加新字段 |
| `backend/main.py` | 无需修改 | `model_dump()` 自动覆盖新字段 |
| `frontend/index.html` | 修改 | 新增 `suggestion` 展示样式和模板 |

## 5. 流程图

```
用户发送消息
    │
    ▼
收集 context_messages（store.py）:
    │
    ├─ 推翻后有生成过图片？
    │   ├─ Yes → [最后图片的summary] + 之后的消息（排除 referenced_image、排除 rule_violated）
    │   └─ No  → 从 last_overthrow_index 起所有消息（排除 referenced_image、排除 rule_violated）
    │
    ▼ 追加当前消息 content（analyzer.py）

拼接为 context_str，注入 SYSTEM_PROMPT
    │
    ▼
调用 DeepSeek 分析
    │
    ▼ 返回:
    answer, reason, overthrow, referenced_image,
    summary, suggestion, rule_violated   ← 后两个为新增
    │
    ├─ answer=Yes → 用 summary 生图，前端展示 suggestion
    └─ answer=No  → 前端正常展示分析结果
```

## 6. 风险与注意事项

### 6.1 上下文变长

移除 `answer=Yes` 过滤后，`context_messages` 会包含更多消息（如闲聊、模糊讨论）。这会增加 SYSTEM_PROMPT 长度，但 DeepSeek 的上下文窗口足够大，对 Demo 场景不构成问题。同时变更三的"以最后生成图片 summary 为起点"在一定程度上压缩了历史，两者互相抵消。

### 6.2 上下文起点切换的语义连贯性

以最后生成图片的 summary 作为上下文起点，相当于将之前的讨论"压缩"为一段 summary。如果 summary 丢失了某些讨论细节（如用户先前提到的约束条件），后续 summary 可能无法引用这些细节。对于 Demo 场景可接受。

### 6.3 向后兼容

`suggestion` 默认为 `None`，`rule_violated` 默认为 `False`，不影响已有消息。`get_context_messages` 的过滤条件放宽后，历史消息中 `answer=No` 但已有 `analysis` 的消息也会被纳入（只要未违反规则），这是预期行为。
