# 11. 建议展示优化、Summary 总结优化与 Suggestion Prompts 重构

## 1. 背景与目标

### 1.1 建议展示位置优化

当前改善建议（`suggestion`）和优化 Prompt 建议（`suggestion_prompts`）在 `generating` 阶段就显示在图片上方，用户还没看到图片就先看到建议，体验不佳。应将建议移到图片下方，仅在 `completed` 状态时展示。

### 1.2 Summary 语义去重与问答转陈述

当前 summary 总结存在两个问题：

1. **语义重复**：上下文中多条消息反复提到"设计一个 logo""AI 语音社交""日本二次元"，总结后的 summary 仍包含这些重复语义，导致 prompt 冗长且重复。
2. **问答残留**：上下文中可能包含问答形式的对话（如系统问"喜欢哪种风格？"用户答"极简"），总结后 summary 应转换为陈述性描述（如"风格采用极简风格"），而非保留问答原文。

应在 SYSTEM_PROMPT 的规则 7 中同时强化去重和问答转陈述要求。

### 1.3 Suggestion Prompts 结构重构

当前 `suggestion_prompts` 是一维字符串数组，每条是一个完整的设计 prompt。用户希望改为**双层结构**：外层约 3 条，每条聚焦一个设计维度（如风格、配色、光影），内层列出 3-5 个可选项。每个维度内只能单选一个选项，跨维度可自由组合，最终选中项拼接后作为优化消息发送。

## 2. 变更 1：建议展示位置调整

### 2.1 前端模板变更（index.html）

#### generating 模板

移除 `generating` 模板中的 `card-suggestion` 和 `suggestion-prompts` 区块。generating 阶段只展示：badge → reason → summary → spinner。

#### completed 模板

将 `card-suggestion` 和 `suggestion-prompts` 区块移到 `card-image` 的**下方**。展示顺序变为：badge → reason → summary → 图片 → 改善建议 → 优化 Prompt 建议。

### 2.2 后端变更

无。数据结构和 API 不变，仅前端展示位置调整。

## 3. 变更 2：Summary 语义去重与问答转陈述

### 3.1 SYSTEM_PROMPT 规则 7 增强（analyzer.py）

在规则 7a 和 7c 中增加去重与问答转陈述要求。将现有描述：

```
对下方"历史设计需求上下文"中与设计相关的内容进行语义总结，忽略其中与设计无关的闲聊、问候、流程性讨论等。如果存在冲突（如先说"背景色为黄色"后说"背景色改为绿色"），以后者为准进行合并。summary 应是一段完整的、可直接用于生成图片的设计描述。
```

增强为：

```
对下方"历史设计需求上下文"中与设计相关的内容进行语义总结，忽略其中与设计无关的闲聊、问候、流程性讨论等。总结时必须消除语义重复：如果多条消息重复提到相同的设计要素（如多次提到"设计一个logo"、多次提到目标用户群体、多次提到同一风格），只保留一次，避免 summary 中出现冗余描述。如果上下文中包含问答形式的对话（如"喜欢哪种风格？""极简"），必须将其转换为陈述性描述（如"风格采用极简风格"），summary 中不应出现疑问句或零散的回答片段。如果存在冲突（如先说"背景色为黄色"后说"背景色改为绿色"），以后者为准进行合并。summary 应是一段精炼、无冗余、全部为陈述句的、可直接用于生成图片的设计描述。
```

规则 7c（再设计场景）同理增加去重与问答转陈述要求。

### 3.2 后端解析 & 前端

无变更。summary 仍为 `Optional[str]`，去重与问答转陈述逻辑均在 LLM 端完成。

## 4. 变更 3：Suggestion Prompts 结构重构

### 4.1 数据模型变更（models.py）

将 `suggestion_prompts` 从 `Optional[list[str]]` 改为双层结构：

```python
class SuggestionDimension(BaseModel):
    question: str
    options: list[str]

class AnalysisResult(BaseModel):
    answer: str
    reason: str
    overthrow: bool = False
    referenced_image: Optional[str] = None
    summary: Optional[str] = None
    suggestion: Optional[str] = None
    suggestion_prompts: Optional[list[SuggestionDimension]] = None  # 重构
    rule_violated: bool = False
```

每个 `SuggestionDimension` 包含：
- `question`：设计维度的引导问题，如"哪种风格比较好？""你喜欢哪种配色？""将光影改成如下的一种试试。"
- `options`：该维度下 3-5 个具体可选项，如 `["扁平化", "3D立体", "极简", "复古", "赛博朋克"]`

### 4.2 SYSTEM_PROMPT 变更（analyzer.py）

#### 4.2.1 输出格式更新

将 `suggestion_prompts` 的描述从：

```
- suggestion_prompts: 当 answer 为 "Yes" 时，基于 summary 生成约 3 条优化后的具体设计 prompt（详见规则 8）。当 answer 为 "No" 时为 null
```

改为：

```
- suggestion_prompts: 当 answer 为 "Yes" 时，基于 summary 按设计维度给出优化建议（详见规则 8）。当 answer 为 "No" 时为 null
```

#### 4.2.2 规则 8b 重写

将现有规则 8b：

```
b) suggestion_prompts：基于 summary，将 suggestion 中的改善方向具体化，生成约 3 条优化后的完整设计 prompt。要求：
   - 每条 prompt 是 summary 的增强版本，补充了具体的设计细节（如风格、材质、光影、构图、配色等）
   - 不同 prompt 之间应体现差异化的设计方向，给用户多样化选择
   - 每条 prompt 应完整、自洽，可直接作为文生图模型的输入
   - 返回格式为 JSON 数组，如 ["prompt1", "prompt2", "prompt3"]
```

改为：

```
b) suggestion_prompts：基于 summary 中缺失或可改进的设计维度，生成约 3 个维度的优化建议。要求：
   - 每个维度聚焦一个具体设计方面（如风格、配色、光影、材质、构图、字体等），以引导性问题呈现
   - 每个维度下列出 3-5 个具体可选项，每个选项是一个简短的描述词或短语，可直接用于优化生图 prompt
   - 不同维度之间不应重叠（如不要同时出现"配色方案"和"颜色风格"两个维度）
   - 返回格式为 JSON 数组，每个元素包含 question 和 options 两个字段：
     [{"question": "哪种风格比较好？", "options": ["扁平化", "3D立体", "极简", "复古", "赛博朋克"]}, ...]
```

#### 4.2.3 参考示例更新

所有 `answer=Yes` 的示例需更新 `suggestion_prompts` 为双层结构。以示例 2 为例：

现有：
```json
"suggestion_prompts": ["设计一个扁平化风格的红色logo，白色背景，简洁现代感", "设计一个3D立体风格的红色logo，带有渐变光泽效果，深色背景", "设计一个红色极简logo，圆形构图，包含品牌首字母文字"]
```

改为：
```json
"suggestion_prompts": [{"question": "哪种风格比较好？", "options": ["扁平化", "3D立体", "极简", "复古"]}, {"question": "你喜欢哪种背景？", "options": ["白色背景", "深色背景", "透明背景", "渐变背景"]}, {"question": "要加什么细节？", "options": ["品牌首字母文字", "渐变光泽效果", "阴影立体感", "纹理质感"]}]
```

完整示例对照表：

| 示例 | answer | suggestion_prompts 处理 |
|------|--------|------------------------|
| 1. 讨论阶段 | No | null |
| 2. 红色logo | Yes | 3 个维度：风格/背景/细节 |
| 3. 推翻+蓝色 | Yes | 3 个维度：风格/配色深浅/字体 |
| 4. 图2改字体 | Yes | 3 个维度：放大程度/字重/字间距 |
| 5. 多图引用 | No | null |
| 6. 图1改红色+阴影 | Yes | 3 个维度：红色色调/阴影方向/阴影效果 |
| 7. 再设计 | Yes | 3 个维度：质感/光影/背景 |
| 8. 纯推翻 | No | null |
| 9. 不存在图片 | No | null |

### 4.3 解析新字段（analyzer.py）

`analyze_message` 中解析 `suggestion_prompts` 不变（`result.get("suggestion_prompts")`），因为 Pydantic 会自动将 `list[dict]` 解析为 `list[SuggestionDimension]`。

### 4.4 main.py

无需修改。`model_dump()` 会自动将 `SuggestionDimension` 序列化为 `{"question": ..., "options": [...]}`。

### 4.5 前端变更（index.html）

#### 4.5.1 CSS 样式调整

新增维度分组样式：

```css
.suggestion-prompts .sp-dimension {
  margin-bottom: 10px;
}
.suggestion-prompts .sp-dimension:last-child {
  margin-bottom: 0;
}
.suggestion-prompts .sp-question {
  font-size: 13px;
  color: #5b21b6;
  font-weight: 600;
  margin-bottom: 4px;
}
.suggestion-prompts .sp-options {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.suggestion-prompts .sp-option {
  padding: 4px 10px;
  border: 1px solid #ddd6fe;
  border-radius: 16px;
  font-size: 12px;
  color: #4c1d95;
  cursor: pointer;
  transition: all .2s;
  user-select: none;
}
.suggestion-prompts .sp-option:hover {
  background: #ede9fe;
}
.suggestion-prompts .sp-option.selected {
  background: #7c3aed;
  color: #fff;
  border-color: #7c3aed;
}
```

移除原有的 `.sp-item` 和 `.sp-item input[type="checkbox"]` 样式（不再使用复选框列表形式）。

#### 4.5.2 HTML 模板

将现有的平铺复选框列表改为按维度分组的 Chip 选择器：

```html
<div v-if="msg.analysis.suggestion_prompts && msg.analysis.suggestion_prompts.length > 0"
     class="suggestion-prompts">
  <div class="sp-title">优化建议（可选择后 Apply）：</div>
  <div v-for="(dim, dIdx) in msg.analysis.suggestion_prompts" :key="dIdx"
       class="sp-dimension">
    <div class="sp-question">{{ dim.question }}</div>
    <div class="sp-options">
      <span v-for="(opt, oIdx) in dim.options" :key="oIdx"
            class="sp-option"
            :class="{ selected: isOptionSelected(msg.message_id, dIdx, oIdx) }"
            @click="toggleOption(msg.message_id, dIdx, oIdx)">
        {{ opt }}
      </span>
    </div>
  </div>
  <button class="sp-apply-btn"
          @click="applyOptions(msg.message_id, msg.analysis.suggestion_prompts)"
          :disabled="getTotalSelectedCount(msg.message_id) === 0 || sending">
    Apply ({{ getTotalSelectedCount(msg.message_id) }})
  </button>
</div>
```

#### 4.5.3 Vue 响应式逻辑

将原有 `selectedPrompts`（`Map<message_id, Set<index>>`）重构为双层单选结构（每个维度最多选中一个选项）：

```javascript
// selectedPrompts: Map<message_id, Map<dimensionIndex, optionIndex>>
// 每个维度只能选中一个选项（单选），值为 optionIndex 或 undefined

function toggleOption(messageId, dimIdx, optIdx) {
  const msgMap = selectedPrompts.value.get(messageId) || new Map()
  if (msgMap.get(dimIdx) === optIdx) {
    msgMap.delete(dimIdx)
  } else {
    msgMap.set(dimIdx, optIdx)
  }
  selectedPrompts.value.set(messageId, msgMap)
}

function isOptionSelected(messageId, dimIdx, optIdx) {
  const msgMap = selectedPrompts.value.get(messageId)
  if (!msgMap) return false
  return msgMap.get(dimIdx) === optIdx
}

function getTotalSelectedCount(messageId) {
  const msgMap = selectedPrompts.value.get(messageId)
  return msgMap ? msgMap.size : 0
}

function applyOptions(messageId, dimensions) {
  const msgMap = selectedPrompts.value.get(messageId)
  if (!msgMap || msgMap.size === 0 || sending.value) return

  const parts = []
  for (const [dimIdx, optIdx] of [...msgMap.entries()].sort((a, b) => a[0] - b[0])) {
    const dim = dimensions[dimIdx]
    if (!dim) continue
    const optText = dim.options[optIdx]
    if (optText) parts.push(optText)
  }
  if (parts.length === 0) return

  selectedPrompts.value.delete(messageId)
  send(parts.join('。'))
}
```

移除原有的 `togglePrompt`、`isPromptSelected`、`getSelectedCount`、`applyPrompts` 四个函数。

在 `setup()` 的 return 中替换暴露：

```javascript
return {
  ...,
  selectedPrompts, toggleOption, isOptionSelected, getTotalSelectedCount, applyOptions,
}
```

#### 4.5.4 Apply 拼接规则

- 每个维度最多选中一个选项（单选）
- 各维度选中的选项之间用中文句号（`。`）连接，如 `"扁平化。白色背景。渐变光泽效果"`
- 拼接后的文本通过 `send(text)` 发送，走正常 DeepSeek 分析 → 生图流程

## 5. 改动文件清单

| 文件 | 改动内容 |
|------|---------|
| `backend/models.py` | 新增 `SuggestionDimension` 模型；`AnalysisResult.suggestion_prompts` 类型改为 `Optional[list[SuggestionDimension]]` |
| `backend/analyzer.py` | 规则 7a/7c 增加去重与问答转陈述要求；规则 8b 重写为维度结构；输出格式更新；9 个参考示例更新 |
| `frontend/index.html` | `generating` 模板移除建议区块；`completed` 模板调整顺序（图片在建议上方）；CSS 新增 `.sp-dimension`/`.sp-question`/`.sp-options`/`.sp-option` 样式，移除 `.sp-item` 样式；Vue 函数替换为 `toggleOption`/`isOptionSelected`/`getTotalSelectedCount`/`applyOptions` |
| `backend/main.py` | **无需修改** |

## 6. 注意事项

1. **generating 阶段不展示建议**：图片生成中只显示 summary 和 spinner，建议等图片生成完成后再展示，让用户先看到结果再考虑优化。
2. **summary 去重与问答转陈述仅靠 LLM**：通过 SYSTEM_PROMPT 强化指令实现，不做后处理。如果效果不理想，后续可考虑增加后处理逻辑。
3. **Chip 选择器交互**：每个维度内单选（如只能选"扁平化"或"极简"中的一个），跨维度可组合。再次点击已选中的 Chip 取消选择。
4. **Apply 拼接**：各维度选中项之间用句号连接。拼接后的文本作为普通消息发送，DeepSeek 会重新分析并生成新的 summary。
5. **向后兼容**：如果 LLM 返回旧格式（`list[str]`），Pydantic 解析会失败并走 `FAILED` 路径。部署后需确保 SYSTEM_PROMPT 更新生效。
