# 10. Suggestion Prompts 与 Apply 功能

## 1. 背景与目标

当前大模型在 `answer="Yes"` 时返回的 `suggestion` 字段是一段文字建议（如"建议补充 logo 风格、背景色"），仅供用户阅读参考，无法直接用于优化图片生成。

### 目标

1. **大模型返回具体修改建议**：在现有 `suggestion` 基础上，新增 `suggestion_prompts` 字段，包含 3 条左右的具体改进 prompt，每条都是 `summary` 的增强版本，可直接作为文生图 prompt 使用。
2. **前端展示与交互**：在分析面板中逐条展示 `suggestion_prompts`，每条带复选框。用户可选择一条或多条，点击 Apply 按钮后，选中的建议以句号分隔拼接为一条消息发送到对话框，走正常的 DeepSeek 分析 → 生图流程。

## 2. 整体流程

```
用户发消息 → DeepSeek 分析 → 返回 suggestion_prompts（3条）
                                      ↓
                              前端展示带复选框的建议列表
                                      ↓
                             用户勾选 1~N 条，点击 Apply
                                      ↓
                      拼接为 "建议A。建议B。建议C" 的文本消息
                                      ↓
                    调用现有 POST /api/chat/send 发送
                                      ↓
                      正常走 DeepSeek 分析 + 生图流程
```

## 3. 数据模型变更

### 3.1 AnalysisResult（models.py）

新增字段：

```python
class AnalysisResult(BaseModel):
    answer: str
    reason: str
    overthrow: bool = False
    referenced_image: Optional[str] = None
    summary: Optional[str] = None
    suggestion: Optional[str] = None
    suggestion_prompts: Optional[list[str]] = None   # 新增
    rule_violated: bool = False
```

- 当 `answer="Yes"` 时，`suggestion_prompts` 为长度约 3 的字符串列表。
- 当 `answer="No"` 时，`suggestion_prompts` 为 `null`。

### 3.2 序列化

`AnalysisResult` 使用 Pydantic 的 `model_dump()`，新增字段会自动包含在 API 响应中，`main.py` 无需额外修改。

## 4. 后端变更

### 4.1 SYSTEM_PROMPT_TEMPLATE（analyzer.py）

#### 4.1.1 输出格式新增字段

在输出格式说明中追加：

```
- suggestion_prompts: 当 answer 为 "Yes" 时，基于 summary 生成约 3 条优化后的具体设计 prompt（详见规则 8）。当 answer 为 "No" 时为 null
```

#### 4.1.2 规则 8 扩展

将现有规则 8 拆为两部分：

```
8. suggestion 与 suggestion_prompts 规则：当 answer 为 "Yes" 时：
   a) suggestion：（保持不变）分析 summary 作为生图 prompt 的完整性和质量，给出 1-3 条改善建议，以分号分隔。
   b) suggestion_prompts：基于 summary，将 suggestion 中的改善方向具体化，生成约 3 条优化后的完整设计 prompt。要求：
      - 每条 prompt 是 summary 的增强版本，补充了具体的设计细节（如风格、材质、光影、构图、配色等）
      - 不同 prompt 之间应体现差异化的设计方向，给用户多样化选择
      - 每条 prompt 应完整、自洽，可直接作为文生图模型的输入
      - 返回格式为 JSON 数组，如 ["prompt1", "prompt2", "prompt3"]
   当 answer 为 "No" 时，suggestion 和 suggestion_prompts 均为 null。
```

#### 4.1.3 参考示例更新

所有 9 个示例均需增加 `suggestion_prompts` 字段。以示例 2 为例：

现有：
```json
{"answer": "Yes", "reason": "...", "overthrow": false, "referenced_image": null, "summary": "设计一个红色的新logo", "suggestion": "建议补充logo的风格（如扁平化、3D立体等）、背景色以及文字内容", "rule_violated": false}
```

改为：
```json
{"answer": "Yes", "reason": "...", "overthrow": false, "referenced_image": null, "summary": "设计一个红色的新logo", "suggestion": "建议补充logo的风格（如扁平化、3D立体等）、背景色以及文字内容", "suggestion_prompts": ["设计一个扁平化风格的红色logo，白色背景，简洁现代感", "设计一个3D立体风格的红色logo，带有渐变光泽效果，深色背景", "设计一个红色极简logo，圆形构图，包含品牌首字母文字"], "rule_violated": false}
```

对于 `answer="No"` 的示例（1, 5, 8, 9），`suggestion_prompts` 值为 `null`。

完整示例对照表：

| 示例 | answer | suggestion_prompts 处理 |
|------|--------|------------------------|
| 1. 讨论阶段 | No | null |
| 2. 红色logo | Yes | 3 条差异化的红色logo prompt |
| 3. 推翻+蓝色 | Yes | 3 条差异化的蓝色logo prompt |
| 4. 图2改字体 | Yes | 3 条字体调整方向的 prompt |
| 5. 多图引用 | No | null |
| 6. 图1改红色+阴影 | Yes | 3 条红色+阴影细化 prompt |
| 7. 再设计 | Yes | 3 条在原设计方向上细化的 prompt |
| 8. 纯推翻 | No | null |
| 9. 不存在图片 | No | null |

### 4.2 解析新字段（analyzer.py）

在 `analyze_message` 函数中构造 `AnalysisResult` 时，新增：

```python
record.analysis = AnalysisResult(
    ...
    suggestion=result.get("suggestion"),
    suggestion_prompts=result.get("suggestion_prompts"),  # 新增
    rule_violated=result.get("rule_violated", False),
)
```

### 4.3 main.py

无需修改。`_build_message_data` 已通过 `m.analysis.model_dump()` 序列化全部字段，新增的 `suggestion_prompts` 会自动包含在轮询响应中。

## 5. 前端变更（index.html）

### 5.1 新增 CSS 样式

```css
/* ── Suggestion Prompts 列表（浅紫色系，与黄色 .card-suggestion 区分） ── */
.suggestion-prompts {
  margin-top: 8px;
  padding: 8px 12px;
  background: #f5f3ff;
  border: 1px solid #ddd6fe;
  border-radius: 8px;
}
.suggestion-prompts .sp-title {
  font-size: 13px;
  color: #5b21b6;
  font-weight: 600;
  margin-bottom: 6px;
}
.suggestion-prompts .sp-item {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 4px 0;
  font-size: 13px;
  color: #4c1d95;
  line-height: 1.5;
  cursor: pointer;
}
.suggestion-prompts .sp-item:hover {
  background: #ede9fe;
  border-radius: 4px;
}
.suggestion-prompts .sp-item input[type="checkbox"] {
  margin-top: 3px;
  flex-shrink: 0;
  accent-color: #7c3aed;
}
.suggestion-prompts .sp-apply-btn {
  margin-top: 8px;
  padding: 6px 16px;
  background: linear-gradient(135deg, #8b5cf6, #7c3aed);
  color: #fff;
  border: none;
  border-radius: 6px;
  font-size: 13px;
  cursor: pointer;
  transition: opacity .2s;
}
.suggestion-prompts .sp-apply-btn:hover {
  opacity: .9;
}
.suggestion-prompts .sp-apply-btn:disabled {
  opacity: .5;
  cursor: not-allowed;
}
```

### 5.2 Vue 响应式数据

在 `setup()` 中新增：

```javascript
const selectedPrompts = ref(new Map())
```

`selectedPrompts` 是一个 `Map<message_id, Set<index>>`，记录每条消息中用户勾选的 suggestion prompt 索引。

改造现有 `send()` 函数，使其支持接受可选文本参数（不依赖 `inputText`）：

```javascript
async function send(overrideText) {
  const isOverride = typeof overrideText === 'string'
  const text = (isOverride ? overrideText : inputText.value).trim()
  if (!text || sending.value) return
  if (!isOverride) inputText.value = ''
  sending.value = true
  // ... 后续逻辑不变
}
```

注意：使用 `typeof overrideText === 'string'` 判断而非 `overrideText != null`，因为现有模板 `@keydown.enter="send"` 和 `@click="send"` 会将原生事件对象作为第一参数传入，必须区分事件对象与字符串。同时仅在非 override 调用时清空 `inputText`，避免 Apply 操作意外清空用户正在编辑的输入框内容。

新增函数：

```javascript
function togglePrompt(messageId, index) {
  const current = selectedPrompts.value.get(messageId) || new Set()
  if (current.has(index)) {
    current.delete(index)
  } else {
    current.add(index)
  }
  selectedPrompts.value.set(messageId, current)
}

function isPromptSelected(messageId, index) {
  const current = selectedPrompts.value.get(messageId)
  return current ? current.has(index) : false
}

function getSelectedCount(messageId) {
  const current = selectedPrompts.value.get(messageId)
  return current ? current.size : 0
}

function applyPrompts(messageId, prompts) {
  const indices = selectedPrompts.value.get(messageId)
  if (!indices || indices.size === 0 || sending.value) return

  const sorted = [...indices].sort((a, b) => a - b)
  const text = sorted.map(i => prompts[i]).join('。')

  selectedPrompts.value.delete(messageId)
  send(text)
}
```

注意：`applyPrompts` 通过 `send(text)` 直接传递拼接后的文本，不再通过 `inputText` 中转，避免对 `send()` 内部实现的隐式依赖。

在 `setup()` 的 return 中追加暴露：

```javascript
return {
  ...,
  selectedPrompts, togglePrompt, isPromptSelected, getSelectedCount, applyPrompts,
}
```

### 5.3 HTML 模板变更

在 `generating` 和 `completed` 两个 template 中，**保留**现有的 `suggestion` 文字建议展示，在其之后追加 `suggestion_prompts` 可选列表。

以 `completed` template 为例，在已有的 `card-suggestion` div 之后，新增以下 `suggestion-prompts` 区块：

```html
<!-- 以下为已有代码（保持不变） -->
<div v-if="msg.analysis.suggestion" class="card-suggestion">
  改善建议: {{ msg.analysis.suggestion }}
</div>
<!-- ↓↓↓ 以下为新增代码 ↓↓↓ -->
<div v-if="msg.analysis.suggestion_prompts && msg.analysis.suggestion_prompts.length > 0"
     class="suggestion-prompts">
  <div class="sp-title">优化 Prompt 建议（可选择后 Apply）：</div>
  <div v-for="(sp, idx) in msg.analysis.suggestion_prompts" :key="idx"
       class="sp-item" @click="togglePrompt(msg.message_id, idx)">
    <input type="checkbox"
           :checked="isPromptSelected(msg.message_id, idx)"
           @click.stop="togglePrompt(msg.message_id, idx)" />
    <span>{{ sp }}</span>
  </div>
  <button class="sp-apply-btn"
          @click="applyPrompts(msg.message_id, msg.analysis.suggestion_prompts)"
          :disabled="getSelectedCount(msg.message_id) === 0 || sending">
    Apply ({{ getSelectedCount(msg.message_id) }})
  </button>
</div>
```

`generating` template 同理，但需注意：`generating` 模板的外层 `v-else-if` 不保证 `msg.analysis` 非空（与 `completed` 不同），因此所有条件需加 `msg.analysis &&` 前缀，如 `v-if="msg.analysis && msg.analysis.suggestion_prompts && msg.analysis.suggestion_prompts.length > 0"`，与该模板中已有的 `msg.analysis && msg.analysis.suggestion` 写法保持一致。

### 5.4 消息发送流程

Apply 按钮点击后的执行路径：

1. 检查 `sending` 状态，若正在发送则忽略
2. 从 `selectedPrompts` 中取出该消息被勾选的 prompt 索引
3. 按索引顺序提取对应 prompt 文本，以中文句号拼接为一条完整消息
4. 清除该消息的选中状态
5. 调用 `send(text)` 直接传入拼接后的文本
6. 后续流程与用户手动输入文本完全一致：`POST /api/chat/send` → DeepSeek 分析 → 生图

## 6. 改动文件清单

| 文件 | 改动内容 |
|------|---------|
| `backend/models.py` | `AnalysisResult` 新增 `suggestion_prompts: Optional[list[str]] = None` |
| `backend/analyzer.py` | SYSTEM_PROMPT 输出格式、规则 8、9 个参考示例更新；`analyze_message` 解析新字段 |
| `frontend/index.html` | CSS 新增 `.suggestion-prompts` 系列样式；`send()` 改造为支持可选文本参数；Vue 新增 `selectedPrompts`/`togglePrompt`/`isPromptSelected`/`getSelectedCount`/`applyPrompts`；HTML 模板新增复选框列表与 Apply 按钮 |
| `backend/main.py` | **无需修改**（自动序列化） |

## 7. 注意事项

1. **Apply 拼接规则**：选中的 prompt 按原始顺序拼接，使用中文句号（`。`）作为分隔符（如 `"A。B。C"`）。注意前端 `join('。')` 不添加尾部句号，与后端 `_join_prompts`（每段末尾补句号）略有不同，但无功能影响——Apply 文本到达后端后会被 `_join_prompts` 统一处理。
2. **Apply 后的消息类型**：Apply 发出的是普通文本消息（`msg_type="text"`），在聊天面板中显示拼接后的完整文字。
3. **多选语义**：用户可选 1~N 条。选多条时各条 prompt 顺序拼接，DeepSeek 会对拼接后的文本重新做语义总结，因此最终 `summary` 可能是多条建议的融合。
4. **suggestion 保留**：`suggestion` 字段（文字建议）继续展示在 `suggestion_prompts` 列表上方，作为整体性的改进方向说明。
5. **generating 阶段的交互**：在图片生成中（`status=generating`）也展示 suggestion_prompts，用户可以提前选择，但 Apply 行为不影响当前正在生成的图片，而是发起新一轮生成。
