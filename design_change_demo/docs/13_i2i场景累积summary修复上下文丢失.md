# 13 i2i 场景累积 summary 修复上下文丢失

## 一、问题背景

### 1.1 现象

当用户引用某张图片（i2i 场景）后，后续消息的上下文丢失了该图片之前的所有设计需求。

**复现步骤：**

1. 消息 1~9 逐步描述设计需求，消息 9 触发 t2i 生成图3，其 `analysis.summary` 包含 1~9 的完整设计总结（如"设计一个红色极简风格的圆形 logo，背景为白色，使用无衬线字体"）。
2. 用户发送消息 10："在图3的基础上把字体改大"。系统按 SYSTEM_PROMPT 规则 7b（图生图场景），返回 `summary = "把字体改大"`。消息 10 生图成功，`image_path` 被设置。
3. 用户发送消息 11："背景色改为蓝色"。此时 `get_context_messages` 查找最后一条有 `image_path` 的消息——是消息 10。于是上下文 = `["把字体改大", "背景色改为蓝色"]`。

**结果：** 消息 1~9 积累的设计描述（红色、极简风格、圆形、白色背景、无衬线字体等）全部丢失，LLM 只能基于"把字体改大。背景色改为蓝色。"做总结，生成的图片与用户预期严重偏离。

### 1.2 根因

`get_context_messages`（store.py 第 89-121 行）的上下文构建逻辑：当存在已生成图片的消息时，以**最后一张图片的 `analysis.summary`** 为上下文起点。

这一设计的前提假设是：最后一张图的 summary 能代表截至该消息为止的完整设计描述。对于 t2i 场景确实如此（规则 7a 要求全量总结），但对 i2i 场景不成立——规则 7b 要求 summary **仅包含当前消息的修改增量**，不包含被引用图片的设计上下文。

**本质矛盾：** `analysis.summary` 在不同场景下的语义不一致（t2i = 完整描述，i2i = 增量修改），但 `get_context_messages` 统一将其视为完整描述。

## 二、方案概述

在 `MessageRecord` 上新增 `accumulated_summary` 字段，表示**截至该消息为止的完整设计描述**。在每次生图成功后计算并存储：

- **t2i / 再设计场景**：`accumulated_summary = analysis.summary`（LLM 返回的已经是全量总结）
- **i2i 场景**：`accumulated_summary = 被引用图片消息的 accumulated_summary + 当前 analysis.summary`

`get_context_messages` 取最后一张图的 `accumulated_summary`（而非 `analysis.summary`）作为上下文起点。

### 修复后的行为

沿用上述复现步骤：

1. 消息 9（t2i）生图成功：`accumulated_summary = "设计一个红色极简风格的圆形 logo，背景为白色，使用无衬线字体"`
2. 消息 10（i2i，引用图3 = 消息 9 的产出）生图成功：`accumulated_summary = "设计一个红色极简风格的圆形 logo，背景为白色，使用无衬线字体。把字体改大。"`（由 `_join_prompts` 拼接，自动补尾部句号）
3. 消息 11 的 `get_context_messages` 找到最后一张图（消息 10），取其 `accumulated_summary`：上下文 = `["设计一个红色极简风格的圆形 logo，背景为白色，使用无衬线字体。把字体改大。", "背景色改为蓝色"]`

设计上下文完整保留。

## 三、详细设计

### 3.1 models.py — MessageRecord 新增字段

```python
class MessageRecord(BaseModel):
    # ... 现有字段不变 ...
    accumulated_summary: Optional[str] = None
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `accumulated_summary` | `Optional[str]` | 截至该消息生图时的完整设计描述。仅在生图成功后被赋值。默认 `None` |

**为什么不放在 `AnalysisResult` 中：** `accumulated_summary` 不是 LLM 的输出，而是系统在生图成功后基于链路计算得出的，属于 `MessageRecord` 的生命周期状态。

### 3.2 store.py — 新增查询方法

新增 `get_image_message_by_label` 方法，根据图片标签查找对应的 `MessageRecord`（而非仅返回路径），供 analyzer 获取被引用图片的 `accumulated_summary`。

```python
def get_image_message_by_label(self, session_id: str, label: str) -> Optional[MessageRecord]:
    """根据图片标签查找生成该图片的 MessageRecord。"""
    with self._lock:
        sess = self._get_session(session_id)
        for img in sess.image_history:
            if img["label"] == label:
                target_id = img["message_id"]
                for msg in sess.messages:
                    if msg.message_id == target_id:
                        return msg
    return None
```

### 3.3 store.py — get_context_messages 改用 accumulated_summary

将第 101-104 行的逻辑从使用 `analysis.summary` 改为使用 `accumulated_summary`：

**变更前：**

```python
if last_img_idx >= 0:
    img_msg = msgs[last_img_idx]
    if img_msg.analysis is not None and img_msg.analysis.summary:
        result.append(img_msg.analysis.summary)
```

**变更后：**

```python
if last_img_idx >= 0:
    img_msg = msgs[last_img_idx]
    if img_msg.accumulated_summary:
        result.append(img_msg.accumulated_summary)
    elif img_msg.analysis is not None and img_msg.analysis.summary:
        result.append(img_msg.analysis.summary)
```

优先使用 `accumulated_summary`，若不存在则回退到 `analysis.summary`（兼容历史数据或异常情况）。

### 3.4 analyzer.py — 生图成功后计算 accumulated_summary

在 `analyze_message` 函数的生图成功分支（当前代码第 236-244 行），在设置 `record.status = AnalysisStatus.COMPLETED` 之前，计算并赋值 `accumulated_summary`。

```python
if mode == "t2i":
    t2i_generate(prompt, output_path)
else:
    i2i_generate(image=ref_path, prompt=prompt, output_path=output_path)

# ── 计算 accumulated_summary ──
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
```

**逻辑说明：**

```
生图模式？
├─ t2i / 再设计
│   └─ accumulated_summary = prompt（即 analysis.summary，已是全量总结）
│
└─ i2i
    ├─ 被引用图片的 accumulated_summary 存在？
    │   └─ Yes → accumulated_summary = 被引用图片的 accumulated_summary + 当前 prompt
    │   └─ No  → accumulated_summary = prompt（降级兜底）
```

### 3.5 main.py — 无需修改

`accumulated_summary` 属于内部上下文管理字段，不需要暴露给前端。`_build_message_data` 和轮询 API 均无需感知此字段。

如果后续有调试需要，可以选择在 `_build_message_data` 中加入 `accumulated_summary`，但不是本次变更的必要项。

### 3.6 前端 — 无需修改

前端展示的 summary 仍然使用 `analysis.summary`（对用户而言，i2i 场景下看到"把字体改大"比看到完整累积描述更直观）。`accumulated_summary` 仅用于后端的上下文构建。

## 四、场景验证

### 4.1 基本 t2i 场景（无变化）

| 步骤 | 消息 | summary | accumulated_summary |
|---|---|---|---|
| 1 | "设计一个红色logo" | "设计一个红色的logo" | "设计一个红色的logo" |
| 2 | "背景用白色" | "设计一个红色logo，背景为白色" | "设计一个红色logo，背景为白色" |

消息 2 的 `get_context_messages` = `["设计一个红色的logo", "背景用白色"]` → LLM 总结后 summary 已包含完整信息。t2i 场景下 `accumulated_summary == summary`，行为不变。

### 4.2 i2i 后继续对话（修复场景）

| 步骤 | 消息 | mode | summary | accumulated_summary |
|---|---|---|---|---|
| 1 | "设计一个红色logo，背景白色" | t2i(图1) | "设计一个红色logo，背景为白色" | "设计一个红色logo，背景为白色" |
| 2 | "在图1基础上加阴影" | i2i(图2) | "加阴影" | "设计一个红色logo，背景为白色。加阴影。" |
| 3 | "字体改为宋体" | — | — | — |

消息 3 的 `get_context_messages`：
- 最后有图的消息 = 消息 2
- 取消息 2 的 `accumulated_summary` = "设计一个红色logo，背景为白色。加阴影。"
- 加上消息 3 的 content = "字体改为宋体"
- 最终上下文 = `["设计一个红色logo，背景为白色。加阴影。", "字体改为宋体"]`

**修复前：** 上下文 = `["加阴影", "字体改为宋体"]`（丢失 logo 颜色和背景信息）

### 4.3 连续多次 i2i

| 步骤 | 消息 | mode | summary | accumulated_summary |
|---|---|---|---|---|
| 1 | "设计红色logo" | t2i(图1) | "设计一个红色的logo" | "设计一个红色的logo" |
| 2 | "基于图1加阴影" | i2i(图2) | "加阴影" | "设计一个红色的logo。加阴影。" |
| 3 | "基于图2改背景为蓝色" | i2i(图3) | "改背景为蓝色" | "设计一个红色的logo。加阴影。改背景为蓝色。" |
| 4 | "字体放大" | — | — | — |

消息 4 的 `get_context_messages` = `["设计一个红色的logo。加阴影。改背景为蓝色。", "字体放大"]`

链式 i2i 的完整上下文通过 `accumulated_summary` 的逐级累积完整保留。

### 4.4 i2i 引用非最新图片

| 步骤 | 消息 | mode | summary | accumulated_summary |
|---|---|---|---|---|
| 1 | "设计红色logo" | t2i(图1) | "设计一个红色的logo" | "设计一个红色的logo" |
| 2 | "改为蓝色" | t2i(图2) | "设计一个蓝色的logo" | "设计一个蓝色的logo" |
| 3 | "基于图1加阴影" | i2i(图3) | "加阴影" | "设计一个红色的logo。加阴影。" |
| 4 | "放大字体" | — | — | — |

消息 4 的 `get_context_messages` = `["设计一个红色的logo。加阴影。", "放大字体"]`

用户选择基于图1（而非图2）继续修改，`accumulated_summary` 正确地从图1的上下文分叉，而非图2。

### 4.5 overthrow 场景

| 步骤 | 消息 | 事件 | accumulated_summary |
|---|---|---|---|
| 1 | "设计红色logo" | t2i(图1) | "设计一个红色的logo" |
| 2 | "基于图1加阴影" | i2i(图2) | "设计一个红色的logo。加阴影。" |
| 3 | "之前的方案全部推翻" | overthrow → last_overthrow_index=2, answer=No | — |
| 4 | "做蓝色logo，加个阴影" | t2i(图3) | "设计一个蓝色的logo，加阴影" |

消息 4 的 `get_context_messages`：从 overthrow 点（消息 3）开始扫描，没有找到已生成图片的消息 → 走无图片分支，上下文 = `["之前的方案全部推翻", "做蓝色logo，加个阴影"]`。overthrow 清除了之前的 accumulated_summary 链路，符合预期。

### 4.6 i2i 降级为 t2i（图片不存在）

当用户引用了不存在的图片标签时，analyzer 已有降级逻辑将 mode 从 i2i 降级为 t2i。此时 `analysis.referenced_image` 仍有值但 `mode == "t2i"`。

按 3.4 节的逻辑，由于 `mode != "i2i"`，走 else 分支，`accumulated_summary = prompt`，即 LLM 的 summary。由于降级场景下 `analysis.summary` 只是修改增量（如"加阴影"），`accumulated_summary` 也只有增量，这在降级场景下可接受（因为引用的图片本就不存在，不存在可继承的上下文）。

## 五、文件变更清单

| 文件 | 操作 | 改动量 | 说明 |
|---|---|---|---|
| `backend/models.py` | 修改 | **小** | `MessageRecord` 新增 `accumulated_summary: Optional[str] = None` |
| `backend/store.py` | 修改 | **小** | 新增 `get_image_message_by_label` 方法；`get_context_messages` 改用 `accumulated_summary` |
| `backend/analyzer.py` | 修改 | **小** | 生图成功后计算 `accumulated_summary` |
| `backend/main.py` | 无需修改 | **无** | — |
| `frontend/index.html` | 无需修改 | **无** | — |

## 六、风险与注意事项

### 6.1 accumulated_summary 累积膨胀

随着 i2i 链的增长，`accumulated_summary` 会越来越长（每次 i2i 都在前面的基础上追加修改描述）。对于 Demo 场景，i2i 链通常不会太长（5~10 次），问题不大。

**缓解手段（可选）**：当 `accumulated_summary` 超过一定字符长度（如 500 字）时，触发一次 LLM 调用进行压缩总结。这属于后续优化，不在本次范围内。

### 6.2 简单拼接 vs 语义合并

本方案使用 `_join_prompts` 做文本拼接（句号连接），而非调用 LLM 做语义合并。这意味着如果 i2i 修改与原始描述存在冲突（如原 summary 是"背景为白色"，i2i 修改是"改背景为蓝色"），`accumulated_summary` 会同时包含两者："背景为白色。改背景为蓝色。"

这在大多数场景下不构成问题，因为 `accumulated_summary` 最终作为 `get_context_messages` 的一部分输入给 LLM，LLM 在总结时会按规则 7a 的冲突消解规则（"以后者为准"）正确处理。

### 6.3 向后兼容

`accumulated_summary` 默认为 `None`，对已有消息无影响。`get_context_messages` 的回退逻辑确保：如果 `accumulated_summary` 不存在，仍使用 `analysis.summary`，与变更前行为一致。

### 6.4 线程安全

`accumulated_summary` 的赋值发生在 `gen_lock` 持有期间（与 `image_path`、`status` 等字段同一时机），不引入新的并发问题。`get_image_message_by_label` 在 `_lock` 内执行，线程安全。
