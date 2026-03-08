## 一、问题背景

当前设计中（`06_需求总结与默认无依赖.md` 第 142-143 行），当 `referenced_image` 不为 null 时，系统在代码层面直接将 `summary` 覆盖为 `record.content`（用户原始消息）。

这导致传给 i2i 接口的 prompt 可能包含图片引用前缀，例如：

- 用户消息：`"在图3的基础上将背景改为绿色"`
- 覆盖后 summary：`"在图3的基础上将背景改为绿色"`（原始消息原封不动）
- 理想 prompt：`"将背景改为绿色"`（仅修改意图）

"在图3的基础上"这类引用性表述对 flux i2i 接口没有意义（图片已通过 `image` 参数传入），反而可能干扰生图效果。

## 二、方案设计

将 i2i 场景的 summary 生成也交由 LLM 处理。通过 SYSTEM_PROMPT 规则指引 LLM：当 `referenced_image` 不为 null 时，`summary` 应仅总结当前消息中的修改意图，去除图片引用表述。

### 核心变更

1. **移除代码层面的 summary 覆盖**：删除 `analyzer.py` 中 `if record.analysis.referenced_image: record.analysis.summary = record.content`
2. **更新 SYSTEM_PROMPT 规则**：将现有规则 5 拆分为两个子场景，明确 i2i 场景下的总结行为
3. **更新前端 summary 展示逻辑**：i2i 场景下 summary 不再等于原始消息，应正常展示

---

## 三、`analyzer.py` — 变更详情

### 3.1 SYSTEM_PROMPT 变更

**输出格式 `summary` 字段描述更新**：

旧描述：
```
- summary: 当 answer 为 "Yes" 时，对历史设计需求上下文进行语义总结，解决冲突和重复后形成一段完整的设计描述。当 answer 为 "No" 时为 null
```

新描述：
```
- summary: 当 answer 为 "Yes" 时，提供用于生图的设计描述（具体总结方式见规则 5）。当 answer 为 "No" 时为 null
```

**规则 5 更新**：

旧规则 5：

```
5. summary 总结规则：当 answer 为 "Yes" 时，对下方"历史设计需求上下文"中的所有内容进行语义总结。
   如果存在冲突（如先说"背景色为黄色"后说"背景色改为绿色"），以后者为准进行合并。
   summary 应是一段完整的、可直接用于生成图片的设计描述。
```

新规则 5：

```
5. summary 总结规则：当 answer 为 "Yes" 时，根据 referenced_image 分两种情况：
   a) referenced_image 为 null（文生图场景）：对下方"历史设计需求上下文"中的所有内容进行语义总结。
      如果存在冲突（如先说"背景色为黄色"后说"背景色改为绿色"），以后者为准进行合并。
      summary 应是一段完整的、可直接用于生成图片的设计描述。
   b) referenced_image 不为 null（图生图场景）：仅总结当前消息中的修改意图，去除图片引用表述
      （如"在图2的基础上"、"基于图3"等）。summary 应是纯粹的修改描述，不包含对图片的引用。
```

### 3.2 更新参考示例

旧示例 4：

```
4. 在图2的基础上把字体改大一些。
{"answer": "Yes", "reason": "基于已有图片进行修改", "overthrow": false, "referenced_image": "图2", "summary": "把字体改大一些"}
```

此示例已符合新规则（summary 不包含"在图2的基础上"），保留不变。

新增示例（覆盖更复杂的引用表述）：

```
6. 参考图1，把logo颜色改为红色并加上阴影效果。
{"answer": "Yes", "reason": "基于已有图片进行修改", "overthrow": false, "referenced_image": "图1", "summary": "把logo颜色改为红色并加上阴影效果"}
```

### 3.3 移除代码层面的 summary 覆盖

`analyze_message` 函数中，删除以下代码：

```python
if record.analysis.referenced_image:
    record.analysis.summary = record.content
```

LLM 返回的 `summary` 直接使用，不再做覆盖。已有的 summary 空值回退机制（`if not prompt: prompt = record.content`）作为兜底保留。

---

## 四、`frontend/index.html` — 展示逻辑更新

### 4.1 移除 `!referenced_image` 过滤条件

旧逻辑：当 `referenced_image` 不为 null 时，跳过 summary 展示（因为 summary == 原始消息，展示冗余）。

新逻辑：summary 由 LLM 总结后不再等于原始消息，所有场景下只要 `summary` 存在即展示。

涉及两处 `v-if`：

1. **generating 模板**：`v-if="msg.analysis && msg.analysis.summary && !msg.analysis.referenced_image"` → `v-if="msg.analysis && msg.analysis.summary"`
2. **completed 模板**：`v-if="msg.analysis.summary && !msg.analysis.referenced_image"` → `v-if="msg.analysis.summary"`

---

## 五、`06_需求总结与默认无依赖.md` — 文档更新

### 5.1 删除"说明（代码层面）"段落

删除第 142-143 行的"i2i 场景 summary 覆盖"说明，替换为对新 SYSTEM_PROMPT 规则的引用。

### 5.2 更新 4.2 节"解析 LLM 结果"

删除 `summary 覆盖` 条目。

### 5.3 更新 7.1 节"分析卡片扩展"

删除"当 `analysis.referenced_image` 不为 null 时跳过 summary 展示"的描述。

### 5.4 更新 4.1 节 `summary` 输出字段描述

06 文档 4.1 节中对 `summary` 字段的描述（"当 answer=Yes 时，对上述历史上下文进行语义总结"）需同步更新，改为引用规则 5 的双场景描述，与 SYSTEM_PROMPT 保持一致。

### 5.5 更新风险点 4

旧描述侧重"覆盖机制规避语义冲突"，新描述改为"依赖 LLM 去除引用表述的能力"。

---

## 六、其他文件 — 无变更

| 文件 | 变更 |
|---|---|
| `models.py` | 无 |
| `store.py` | 无 |
| `main.py` | 无 |
| `flux.py` | 无 |

---

## 七、改动范围汇总

| 文件 | 改动类型 | 改动量 |
|---|---|---|
| `analyzer.py` | SYSTEM_PROMPT 输出格式 summary 描述更新；规则 5 拆分；新增示例；删除 summary 覆盖代码 | **小** |
| `frontend/index.html` | 两处 `v-if` 移除 `!referenced_image` 条件 | **小** |
| `06_需求总结与默认无依赖.md` | 同步更新文档描述 | **小** |

---

## 八、风险点

1. **LLM 去除引用表述的能力**：LLM 可能未能完全去除"在图X的基础上"类表述，导致 prompt 仍包含无意义的引用文字。通过提供充分的示例和明确的规则描述来降低风险。summary 空值回退机制仍作为最终兜底。

2. **复杂表述的边界**：用户可能使用非典型引用表述（如"看看图2然后帮我调一下颜色"），LLM 需要从中提取"调一下颜色"作为 summary。SYSTEM_PROMPT 中的示例覆盖了常见模式，但无法穷举所有表达方式。
