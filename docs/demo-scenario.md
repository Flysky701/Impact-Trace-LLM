# Option B 课程演示脚本

用 8～10 分钟回答三个问题。一次修改改变了哪条执行路径，哪些调用者值得回查，审核者拿到了哪些测试证据。先演示 TinyDB 的历史修复，再单独展示第五章任务一的 Codex 受控修改。

## 开始前

按[本机启动说明](local-development.md)启动正式工作台，接入完整历史的 TinyDB，指定 `reviewer`。使用 `developer` 发起分析，审核者另行登录。静态演示关闭 `use_llm`，读取历史和导出均不请求模型。手边没有与 head 匹配的真实目标覆盖率时，保留实际状态。

## 现场顺序

| 时间 | 页面与操作 | 观众可核对的结果 |
| --- | --- | --- |
| 0–1 分钟 | 登录进入项目，在「架构拓扑」下钻到核心文件，选择带锚点的依赖边。 | 「代码仓库」显示相应版本、路径和高亮行。说明依赖方向，完成 UC-01、UC-02。 |
| 1–2 分钟 | 「合并请求」→「新建分析」→「固定双提交对比」，填入下方完整 SHA，标题写“缺失文档 ID 的更新与删除”。 | 展示「文件差异」中的两个 Python 文件，解释 Git 的第三个文档文件。站内 PR 另显示目标尖端、共同祖先和来源提交。 |
| 2–4 分钟 | 在「影响与总览」追到 upsert 的调用行，再开「前后流程图 Diff」，切换前后对照、旧图标红、原始旧图。 | 两图共享缩放，悬停匹配节点，查看删除虚线和新增旁注。用 Enter 打开固定版本源码，核对下表的分支和边变化，完成 UC-03。 |
| 4–5 分钟 | 「检查与覆盖率」展开诊断和已有测试，核对五个新增测试。 | 未导入或版本不匹配时无 0% 假值。有同版报告时上传或粘贴，若有未覆盖变更行，点击跳到 head。模型建议另列。 |
| 5–7 分钟 | 审核者打开「审核与测试」。先留空测试说明，再填写实际意见与未执行原因并提交。 | 示例意见为“请复核全部 ID 缺失时 upsert 的插入分支”。如确未运行，选 `not_run` 并填“仅核对静态差异，尚未在目标仓库运行回归测试”。记录显示「手动记录，平台未执行」。 |
| 7–8 分钟 | 开发者重开报告，导出 Markdown、JSON，查看已审核冻结提示。需要重算时选择「基于此任务重新分析（重试）」。 | 分析、模型、审阅三组徽章独立。原地解释返回 409，子任务显示 `parent_task_id` 关联，旧任务仍有审核。完成 UC-05。 |
| 8–10 分钟 | 打开「AI 修改记录」并按下文出示独立实验材料。 | 明确哪些是用户要求、归档日志、实际补丁以及缺失阶段，完成 UC-04 的材料核对。 |

UC-06 可补充展示已有的模型失败报告或[降级测试](../backend/tests/test_analysis_engine.py)，无需发起付费请求。UC-07 用该文件中的增删、多跳、循环及隔离用例说明，TinyDB 案例 B 只召回一条一跳影响。

## TinyDB 案例 B 讲解卡

[父提交 8a2dc204](https://github.com/msiemens/tinydb/commit/8a2dc204c265c07ce8506a3599a28e720b6dcdd7) `8a2dc204c265c07ce8506a3599a28e720b6dcdd7`（`refactor: improve upsert docs, add operations type hints, test JSONStorage warning (#606)`）→ [目标提交 76d21d26](https://github.com/msiemens/tinydb/commit/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f) `76d21d26c682e1ca6ca25bd8e81edf9f609ac52f`（`fix: skip missing doc_ids in Table.update and Table.remove (#616)`，Fixes #591）。

Git 共 **3 文件，+95 / -20**。`tinydb/table.py` 为 +42 / -17，`tests/test_tinydb.py` 为 +47 / -0，`docs/changelog.rst` 为 +8 / -1。固定双提交分析默认聚焦前两个 Python 文件。站内 PR 按 Git 差异另列变更日志。

终版 `analyze_change` 全量静态分析约 **1.27 s**。下表行号来自 [head 的 table.py](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tinydb/table.py#L416-L654)。图的计数为节点数 / 边数，三项均为 `hasEdgeChanges=True`。

| 方法与范围 | base 行为 | head 行为 | flowGraph 的 base → head |
| --- | --- | --- | --- |
| `Table.update` L416–L490 | `doc_ids is not None` 时直接 `updated_ids = list(doc_ids)`，`updater` 逐项原地修改，遇缺失 ID 抛 `KeyError`，可能留下半更新状态。 | `requested_ids = list(doc_ids)`、`updated_ids = []`。在 `updater` 内先以 `doc_id in table` 过滤，再统一更新。 | 19 / 21 → 20 / 22 |
| `Table.upsert` L566–L606 | 用 `try ... except KeyError` 捕获更新失败。 | 删除已不可达的捕获块，直接 `updated_docs = self.update(document, cond, doc_ids)`，空列表走 `insert`。 | 13 / 16 → 11 / 13 |
| `Table.remove` L608–L654 | `doc_ids is not None` 分支逐项 `table.pop(doc_id)`，缺失时抛错。 | 先以 `doc_id in table` 过滤，再 `del table[doc_id]`。 | 13 / 14 → 14 / 15 |

- **召回真阳性**。`Table.upsert` 在 `tinydb/table.py:L598` 直接调用 `self.update(document, cond, doc_ids)`。反查调用者，`impactRadius` 只有 **Table.update → Table.upsert** 一条，`distance=1`、`alsoChanged=True`、`revision="head"`，锚点为 `tinydb/table.py:L566-L606`。反向 BFS 不再把全部变更根预置到 `visited`，调用者同时改动也会显示「自身也有改动」。
- **排除历史误报**。`Table.update_multiple` L514–L564 未调用 `Table.update`。L535 在内部 `perform_update` 中执行 `table[doc_id].update(fields)`，实际调用 `dict.update`。早期扁平 `ast.walk()` 错归外层并误配同名方法，终版 `_owned_nodes` 通过作用域剪枝消除了误报。
- **说明未解析边界**。[tinydb/database.py L251–L255](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tinydb/database.py#L251-L255) 的 `TinyDB.__getattr__` 把 `db.update(...)`、`db.remove(...)` 动态转发给默认 Table，静态图无法精确确定运行时接收者，不补造这条边。`parseErrorFiles=0`、`skippedFiles=[]`、`truncated=False`、`unresolvedCallCount=1344`，可展开前 50 条明细。总数来自两版，不能全部归因于该转发。

`existingTests` 独立返回 **25 条**，全部 `status="not_run"`。其中 5 条 `source="changed_test"` 覆盖 [tests/test_tinydb.py](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tests/test_tinydb.py#L214-L306) 本次新增的全部回归测试。

| head 行号 | 测试 | 复核内容 |
| --- | --- | --- |
| L214 | `test_remove_ids_missing` | 删除时 ID 缺失 |
| L222 | `test_remove_ids_mixed` | 删除时有效和缺失 ID 混合 |
| L287 | `test_update_ids_missing` | 更新时 ID 缺失 |
| L296 | `test_update_ids_mixed` | 更新时有效和缺失 ID 混合 |
| L306 | `test_doc_id_missing_consistency` | 缺失 ID 处理的一致性 |

其余 **20 条** `source="static_call"` 分布在 `tests/test_tinydb.py`、`tests/test_tables.py`、`tests/test_storages.py`。它们是待复核的静态关联，不能据此声称测试已执行或通过。模型建议另列，不能覆盖已有测试。

## 受控真实 AI 修改记录

第五章任务一以本仓库 `ab9b07e` 为基线，由 Codex 辅助实现批量关闭或重开维护便签。维护者或协作者可提交 1–100 个正整数 ID，查看者应收到 403。任一目标缺失或跨项目，整批回滚并返回 404。重复 ID 按首次出现顺序去重，以唯一 ID 数计数。

| 轮次 | 提示要点（按归档概述） | 实现差异 | 测试观察与采纳 |
| --- | --- | --- | --- |
| R1 | 复用便签与项目权限，增加限量批量状态接口 | 逐条读取、写入并提交 | 缺失与跨项目两例均无法原子回滚，重复 ID 计数错误。部分采纳。 |
| R2 | 追加整批原子性要求 | 单条带项目约束的 `UPDATE ... RETURNING`，匹配数不足时 rollback | 回滚两例通过，重复 ID 仍误报 404。部分采纳。 |
| R3 | 明确重复 ID 保序去重和计数语义 | SQL 前保序去重，全程单事务，以唯一 ID 数核对返回行 | 实验测试全部通过，采纳。 |

| 定位对象 | 故障或改动 | 核对方法 |
| --- | --- | --- |
| D1 逻辑反转 | SQL 将 `resolved` 取反 | 分别关闭、重开并读取最终状态，定位赋值方向。 |
| D2 事务缺陷 | 匹配数检查前提前 commit，404 后已无法回滚 | 混入缺失或跨项目 ID，核对原有记录是否保持原值。 |
| D3 计数边界 | SQL `IN` 按唯一 ID 匹配，应用却用原列表长度比较 | 重复 ID 触发错误 404，统一使用去重后的分母。 |
| 重构回归 | 从 `analyze_change` 拆出 `_flow_comparisons` | 实验同输入输出的 SHA-256 一致。该证据只覆盖归档中的重构对照。 |

**原始材料**来自独立实验归档 `experiment.md` 证据包。`raw_log` 填归档中的三轮提示、`round1.diff` / `round2.diff` 差异及测试运行日志摘录，`raw_log_source` 写明 Codex、证据包和文件名。不要把提示摘要当成逐字记录。

**缺失阶段**在 `missing_stages` 中注明未收录 IDE 逐键原始事件流、外部托管平台 PR 审阅评论。实验分支提交 `e2626938…` 保存在独立归档，主仓对象库未收录该提交对象。复演须接入含该对象的实验仓库并使用完整 SHA。批量接口与重构属于实验，未计入当前工作台路由或主线实现。

在 `ai_change` 表单填写标题、`user_prompt`、固定前后 SHA 和上述三个记录字段。若只持有归档摘要，展示核对表与录入位置即可，不用主仓其他提交代替实验目标，不宣称已从主仓对象重放。已有实际任务时，可核对原始材料与「影响与总览」里的事后解读是否分开。

复查入口见[样例验证](sample-validation.md)和[验收证据总表](verification-evidence.md)。
