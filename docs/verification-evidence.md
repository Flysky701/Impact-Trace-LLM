# Option B 课程验收证据总表

## 1. 交付基线与证据口径

按 Option B 终版实现整理。正式工作台使用 Python 3.13、FastAPI、SQLAlchemy 2.x、SQLite 及 Vue 3、TypeScript、Vite、Dagre + SVG。[数据模型](../backend/app/models.py)定义 14 张业务表，[应用入口](../backend/app/main.py)有 61 个 `/api/...` 路由装饰器，计入同源 SPA 的 `GET /` 共 62 个。拓扑和任务结果按 JSON 保存。图与报告针对选定的 Git 版本，`WORKTREE` 仅用于预审。

| 证据层次 | 签收依据 | 可以得出的结论 |
| --- | --- | --- |
| 源码与定向用例 | 仓库中的模块、接口、组件及测试文件 | 下表的“已交付”表示指定范围已落地。测试文件列的是复核入口。 |
| 固定输入与人工核对 | 第 3 节 TinyDB 历史提交及终版引擎实测记录 | 可核对具体源码、图和影响项，不能据此推算全仓精确率或召回率。 |
| 独立实验 | 第 4 节 Codex 三轮记录、缺陷定位与重构实验 | 证明受控修改过程。主仓未附实验对象及完整原始包。 |
| 自动化结果 | 第 5 节主仓全量单测、覆盖率门禁、CI 与自包含 E2E 验收 | 证明平台自有前后端代码测试通过并达到行覆盖率门禁，端到端闭环可独立复现。 |

平台不运行目标仓库测试，不据导入报告代填人工结论。Python 动态反射、跨语言运行时调用、未解析符号均保留不确定性。TypeScript / JavaScript 解析、外部平台 PR 同步与 Webhook、结构化反馈、历史报告并排比较、多场景自动活动图均未纳入。

## 2. 需求与特性交付总矩阵

编号与[需求规格](requirements.md)一致。下表中项目接口相对 `/api/projects/{project_id}`，任务子操作相对 `/api/projects/{project_id}/analyses/{task_id}`。源码从 [main.py](../backend/app/main.py) 和 [App.vue](../frontend/src/App.vue) 进入。测试文件相对 `backend/tests/` 或 `frontend/tests/`。

复核时可直接打开[分析引擎用例](../backend/tests/test_analysis_engine.py)、[接口用例](../backend/tests/test_option_b_apis.py)、[审阅页面用例](../frontend/tests/ReviewView.test.ts)和[流程图交互用例](../frontend/tests/FlowDiffCanvas.test.ts)。其余文件按模块列在[测试方案](testing-plan.md)中。

### 2.1 核心功能 F1–F10

| 编号 | 功能 | 状态 | 模块、接口与界面 | 验证方式 |
| --- | --- | --- | --- | --- |
| F1 | 用户登录与权限 | 已交付 | `main.py`、`security.py`，`/api/auth/login`、`/api/admin/users`，`App.vue` 与 `AdminAccessModal` | `test_option_b_apis.py` 检查角色、403 和重置密码撤销旧会话。 |
| F2 | 项目管理 | 已交付 | `Project`、`ProjectMember`，`POST /api/projects`、`PATCH /api/projects/{project_id}`、`/members`，`AdminAccessModal` | `test_server_projects.py` 及设置、清空审核者用例。 |
| F3 | 仓库与版本管理 | 已交付 | `git_service.py`，`/refs`、`/commits`、`/files`、`/source`、`/git/*`，`CodeExplorerView`、`GitWorkspaceView` | `test_git_service.py`、`CodeExplorerPreview.test.ts`，固定 SHA 回源。 |
| F4 | 代码解析与图谱构建 | 已交付 | `python_graph.py`、`code_graph.py`、`topology_builder.py`，`/topology`，`OverviewView` | `test_analysis_engine.py` 验证作用域、两语言 CFG、Room 与超限跳过。 |
| F5 | 修改任务与差异分析 | 已交付 | `repo_analyzer.analyze_change`，`POST /analyses`，`ReviewView` 三种输入 | `test_pull_requests.py` 与 `ReviewView.test.ts`，核对两版及 PR 共同祖先。 |
| F6 | 影响范围分析 | 已交付 | `_candidate_callers`、`_impact_radius`，任务详情 `impactRadius`，`ReviewView` | 案例 B 及最短路径、循环、跨版本、截断用例。 |
| F7 | 结构与影响可视化 | 已交付 | `/topology`、`flowComparisons[].flowGraph`，`TopologyCanvas`、`FlowDiffCanvas` | `TopologyCanvasAndAdmin.test.ts`、`FlowDiffCanvas.test.ts`，核对源行及双图交互。 |
| F8 | LLM 解释报告 | 已交付 | `llm_service.py`，`/overview/generate`、`/explain`，`LlmSettingsModal`、`ReviewView` | 模拟提供方响应，检查锚点、元数据及失败保留静态结果。 |
| F9 | 风险审核与测试记录 | 已交付 | `coverage_service.py`、`ReviewRecord`，`/coverage`、`/checks`、`/reviews`，`ChecksView`、`ReviewView` | 覆盖率五态、越权、空说明、追加审核与导出标识。 |
| F10 | 任务状态与历史记录 | 已交付 | `AnalysisTask`，`GET /analyses`、任务详情、`/retry`，`ReviewView` | 比较父子 ID、旧审核、三组状态，检查读取不调用模型。 |

### 2.2 用例 UC-01–UC-07

| 编号 | 用例 | 输入与签收观察 | 证据与结论 |
| --- | --- | --- | --- |
| UC-01 | 进入项目 | 双角色登录并访问已分配与未分配项目，检查角色限制。 | `test_app.py`、`test_option_b_apis.py`，已实现，隐藏项目返回 404，越权写入返回 403。 |
| UC-02 | 理解单版本 | 在模块、子模块、核心文件间下钻，从有依据的边打开同版源码。 | `test_topology_and_permissions.py`、`TopologyCanvasAndAdmin.test.ts`，已实现。 |
| UC-03 | 历史分析 | 输入案例 B 的固定 SHA，核对 3 个方法、1 条影响、25 条测试线索。 | 第 3 节程序输出与人工核对相符。 |
| UC-04 | AI 修改回顾 | 录入要求、前后版本、日志、来源和缺失阶段，重开后与解读分区。 | `ReviewView.test.ts` 和 `test_ai_change_retry_preserves_reviewed_snapshot_and_inputs` 验证功能。第 4 节真实对象需独立归档。 |
| UC-05 | 审核闭环 | 填写意见与未执行原因，追加审核，重开，尝试解释，再重试。 | `test_option_b_apis.py` 验证冻结返回 409、并发写保护和父子任务独立。 |
| UC-06 | 降级与边界 | 分别核对同版本空差异、无效引用、损坏文件、模型异常和未导入覆盖率。 | `test_workbench.py`、`test_analysis_engine.py`、`test_coverage_service.py`。区分无变化、拒绝、部分完成与指标缺失。 |
| UC-07 | 版本与传播 | 以小仓库模拟增删、循环与多跳，确认两版路径各自成立。 | `test_snapshot_isolation_for_modified_deleted_and_added_symbols` 等引擎用例，已实现。 |

### 2.3 功能需求 FR-01–FR-24

| 编号 | 能力 | 状态 | 落地证据或未交付边界 |
| --- | --- | --- | --- |
| FR-01 | 仓库与版本选择 | 已交付 | `git_service.repository_path` 和 `resolve_revision` 校验根目录、解析 SHA。 |
| FR-02 | 代码解析 | 已交付 | `parse_python`、`parse_kotlin`，诊断含 `parseErrorFilePaths`、`skippedFiles`、未解析调用。 |
| FR-03 | 图谱构建 | 已交付 | `repo_topologies.topology_json` 按项目与提交缓存，`analysis_tasks.result_json` 保存分析结果。 |
| FR-04 | 变更识别 | 已交付 | `analyze_change` 生成 `fileChanges` 和变更函数对，站内 PR 补充 Git 文件差异。 |
| FR-05 | 影响分析 | 已交付 | `base`、`head` 分版本反向 BFS，最短距离合并，深度 3、最多 25 项。实际截断返回 `truncated=true`、`truncationReason` 及 `status="partial"`。 |
| FR-06 | LLM 解释 | 已交付 | `sanitize_anchors`、`llm_meta_json`，异常保留静态报告。见 `test_analysis_engine.py`。 |
| FR-07 | 报告展示与导出 | 已交付 | `ReviewView` 与 `export_service.py` 使用已保存结果，`/export?format=markdown` 或 `json`。 |
| FR-08 | 任务状态 | 已交付 | `status`、`error_message`、`llm_status`、最新审核结论分别展示。 |
| FR-09 | 已有测试关联 | 已交付 | `result["existingTests"]` 提供来源、版本、路径、行与 `not_run`，`ChecksView` 另列模型建议。 |
| FR-10 | 误报、遗漏与解释质量反馈 | 未纳入 | 无结构化候选标记。案例 B 的人工核对仅为验收证据。 |
| FR-11 | PR 接入、增量索引与历史报告比较 | 部分交付 | 站内 PR、拓扑缓存已落地，外部 PR、增量索引及历史报告比较未纳入。 |
| FR-12 | 项目结构理解 | 已交付 | `GET /overview`、`GET /topology` 与 `OverviewView` 支持单版本阅读。 |
| FR-13 | AI 修改记录 | 已交付 | `ai_change` 保存 `user_prompt`、`raw_log`、`raw_log_source`、`missing_stages` 和版本。 |
| FR-14 | 登录与角色权限 | 已交付 | `current_user`、`project_contributor`、`project_analyzer`、`project_maintainer` 分层检查。 |
| FR-15 | 项目管理 | 已交付 | 项目 PATCH 可传 `reviewer_id=null`，成员接口分配维护、协作、只读权限。 |
| FR-16 | 风险审核与测试记录 | 已交付 | `POST /reviews` 追加记录，`comment`、`test_notes` 强制非空，显示人工标识。 |
| FR-17 | 历史分析记录 | 已交付 | `GET /analyses/{task_id}` 不请求模型，`POST /retry` 写入 `parent_task_id`。 |
| FR-18 | 前后流程对照与旧图标红 | 已交付 | `_flow_graph` 输出节点、边及匹配，`FlowDiffCanvas` 三模式，旧报告保留步骤兼容。 |
| FR-19 | 分层自动架构图 | 已交付 | `build_topology` 输出 L1/L2/L3，`semanticEdges` 带 `kind`、`anchors`。 |
| FR-20 | 仓库式版本与比较语义 | 已交付 | `pull_request_revisions` 返回共同祖先、来源、目标尖端，另支持双提交及工作区预审。 |
| FR-21 | 检查指标与覆盖率导入 | 已交付 | `POST /coverage`、`GET /checks`，`ChecksView.test.ts` 检查状态、上传与回源。 |
| FR-22 | 上下文代码问答 | 已交付 | `ContextDrawer` 和 `/chats/messages`，先按解析后版本过滤历史再取最近 6 条。 |
| FR-23 | 分层活动图 | 未纳入 | `flowGraph` 对入选变更符号逐个建图，未实现多场景自动活动归纳。 |
| FR-24 | 数据库与数据模型图 | 部分交付 | 模型抽屉展示返回的全部字段（每实体最多 20 个）及双向外键、`onDelete`，未提供通用 schema 对比。 |

### 2.4 增强项 E1–E9

| 编号 | 能力 | 状态 | 依据及边界 |
| --- | --- | --- | --- |
| E1 | 测试关联 | 已交付 | 案例 B 的 5 条变更测试与 20 条静态调用线索。 |
| E2 | 报告导出 | 已交付 | Markdown、JSON 脱敏导出，见 `test_export_service.py`。 |
| E3 | 误报与遗漏反馈 | 未纳入 | 无候选级反馈记录，便签不代替标注。 |
| E4 | 历史报告比较 | 未纳入 | 可重开与关联重试，不能并排比较两份任务报告。 |
| E5 | 代码问答 | 已交付 | `test_chat_sessions.py` 与按解析版本过滤历史的接口用例。 |
| E6 | 第二语言 | 已交付 | Kotlin Tree-sitter 已接入，含 Gradle 与 Room。未解析 TypeScript / JavaScript。 |
| E7 | PR 接入 | 部分交付 | `origin` 拉取及站内 PR。未接 GitHub/GitLab PR 同步和 Webhook。 |
| E8 | 快照复用与增量分析 | 部分交付 | 项目和 SHA 一致时可复用拓扑。工作区不缓存，未做通用增量重算。 |
| E9 | 检查与覆盖率 | 已交付 | 目标仓库报告导入和变更行检查，平台自身覆盖率另计。 |

## 3. TinyDB 案例 B 人工核对与程序输出签收表

[父提交 8a2dc204](https://github.com/msiemens/tinydb/commit/8a2dc204c265c07ce8506a3599a28e720b6dcdd7) `8a2dc204c265c07ce8506a3599a28e720b6dcdd7`（`refactor: improve upsert docs, add operations type hints, test JSONStorage warning (#606)`）→ [目标提交 76d21d26](https://github.com/msiemens/tinydb/commit/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f) `76d21d26c682e1ca6ca25bd8e81edf9f609ac52f`（`fix: skip missing doc_ids in Table.update and Table.remove (#616)`，Fixes #591）。

Git 共 **3 文件，+95 / -20**。`tinydb/table.py` 为 +42 / -17，`tests/test_tinydb.py` 为 +47 / -0，`docs/changelog.rst` 为 +8 / -1。固定双提交分析默认聚焦前两个 Python 文件。站内 PR 按 Git 差异另列变更日志。

终版静态引擎实测性能基准（单机复现，不依赖外部模型）：

| 阶段 | 实测耗时 | 输出规模与校验要点 |
| --- | ---: | --- |
| 双版本静态解析 | 879.99 ms | Base 454.97 ms + Head 425.02 ms；`parseErrorFiles=0`、`skippedFiles=[]` |
| 架构拓扑构建 | 394.26 ms | 12 个生产文件、2,603 行、125 个函数、15 个类、9 个测试文件 |
| 双版本影响分析（`analyze_change`） | 860.07 ms | 含 3 个方法 `flowGraph`、1 条真阳性影响、25 条已有测试线索（冷启动约 1.27 s） |
| 离线脱敏导出（JSON + Markdown） | 71.80 ms | JSON 34.75 ms（97.6 KB）+ Markdown 37.05 ms（75.1 KB），验证无本机路径泄露 |

下表行号来自 [head 的 table.py](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tinydb/table.py#L416-L654)。图的计数为节点数 / 边数，三项均为 `hasEdgeChanges=True`。

| 方法与范围 | base 行为 | head 行为 | flowGraph 的 base → head |
| --- | --- | --- | --- |
| `Table.update` L416–L490 | `doc_ids is not None` 时直接 `updated_ids = list(doc_ids)`，`updater` 逐项原地修改，遇缺失 ID 抛 `KeyError`，可能留下半更新状态。 | `requested_ids = list(doc_ids)`、`updated_ids = []`。在 `updater` 内先以 `doc_id in table` 过滤，再统一更新。 | 19 / 21 → 20 / 22 |
| `Table.upsert` L566–L606 | 用 `try ... except KeyError` 捕获更新失败。 | 删除已不可达的捕获块，直接 `updated_docs = self.update(document, cond, doc_ids)`，空列表走 `insert`。 | 13 / 16 → 11 / 13 |
| `Table.remove` L608–L654 | `doc_ids is not None` 分支逐项 `table.pop(doc_id)`，缺失时抛错。 | 先以 `doc_id in table` 过滤，再 `del table[doc_id]`。 | 13 / 14 → 14 / 15 |

### 影响范围与诊断

| 核对点 | 人工源码证据 | 程序输出及签收判断 |
| --- | --- | --- |
| 真阳性与历史漏报 | `Table.upsert` L566–L606 的 [L598](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tinydb/table.py#L598) 调用 `self.update(document, cond, doc_ids)`，两方法都变了。 | `impactRadius` 仅 1 条 **Table.update → Table.upsert**，`distance=1`、`alsoChanged=True`、`revision="head"`，锚点 `tinydb/table.py:L566-L606`。BFS 不再预填全部变更根，恢复该项，界面标「自身也有改动」。 |
| 历史误报 | `Table.update_multiple` L514–L564 没有调用 `Table.update`。[L535](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tinydb/table.py#L535) 的 `table[doc_id].update(fields)` 位于内部 `perform_update`，实际是 `dict.update`。 | 早期扁平 `ast.walk()` 将调用错归外层并误配目标。`_owned_nodes` 按作用域剪枝，终版已排除这条误报。 |
| 动态转发 | [tinydb/database.py L251–L255](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tinydb/database.py#L251-L255) 的 `TinyDB.__getattr__` 将 `db.update(...)`、`db.remove(...)` 转发给默认 Table。 | 运行时反射无法静态精确解析，不补造调用边。`parseErrorFiles=0`、`skippedFiles=[]`、`truncated=False`、`unresolvedCallCount=1344`，总数来自两版，返回明细至多 50 条。 |

`existingTests` 独立返回 **25 条**，全部 `status="not_run"`。其中 5 条 `source="changed_test"` 覆盖 [tests/test_tinydb.py](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tests/test_tinydb.py#L214-L306) 本次新增的全部回归测试。

| head 行号 | 测试 | 复核内容 |
| --- | --- | --- |
| L214 | `test_remove_ids_missing` | 删除时 ID 缺失 |
| L222 | `test_remove_ids_mixed` | 删除时有效和缺失 ID 混合 |
| L287 | `test_update_ids_missing` | 更新时 ID 缺失 |
| L296 | `test_update_ids_mixed` | 更新时有效和缺失 ID 混合 |
| L306 | `test_doc_id_missing_consistency` | 缺失 ID 处理的一致性 |

其余 **20 条** `source="static_call"` 分布在 `tests/test_tinydb.py`、`tests/test_tables.py`、`tests/test_storages.py`。它们是待复核的静态关联，不能据此声称测试已执行或通过。模型建议另列，不能覆盖已有测试。

复核命令及读图方法见[样例验证](sample-validation.md)。本例是历史修复，未归为 AI 修改。

## 4. 受控真实 AI 修改记录核对表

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

工作台在 `ai_change` 下分别保存原始要求、版本与日志。`use_llm` 只控制事后解释。可按[演示脚本](demo-scenario.md)核对原始材料与界面字段。

## 5. 自动化测试、覆盖率门禁、CI 与交付安全检查清单

| 平台范围与工作目录 | 实测命令 | 通过数 | 行覆盖率 | 分支覆盖率 |
| --- | --- | --- | --- | --- |
| `backend/` 的 `app/` | `pytest --cov=app --cov-branch` | 211 passed | **94.75%**（3,949 / 4,168） | **87.54%**（1,553 / 1,774） |
| `frontend/` 的 `src/**/*.{ts,vue}` | `npm run build` 后执行 `npm run test:coverage` | 101 passed，8 个测试文件 | **91.27%**（2,017 / 2,210） | **82.05%**（2,614 / 3,186） |

[CI](../.github/workflows/ci.yml) 在 push、pull_request 和手动触发时使用 Python 3.13、Node 22，分别运行后端测试与覆盖率、前端构建与单测覆盖率。[跨平台标准库脚本](../scripts/check_coverage.py)读取 Cobertura XML 和 Vitest JSON summary。`python scripts/check_coverage.py --min-line-coverage 75` 要求**两端分别 ≥75%**，默认报告分支覆盖率。后端输出 XML 时需加 `--cov-report=xml:coverage.xml`，详见[复现命令](testing-plan.md)。

### Playwright 端到端验收

自包含 E2E 通过 `frontend/` 下的 `npm run test:e2e`（对应 [Playwright 配置](../frontend/playwright.config.ts) 与 [workspace.spec.ts](../frontend/e2e/workspace.spec.ts)）执行：在独立端口（默认 `18765`）自动拉起隔离 FastAPI 后端、使用临时 SQLite 数据库和临时 Git 仓库，零依赖共享 `data/local/`。用例覆盖双角色登录、架构拓扑、固定 SHA 源码预览、固定双提交影响与 `alsoChanged`、`FlowDiffCanvas` 三模式、`ChecksView` 覆盖率导入与测试分区、脱敏导出、`ai_change` 录入、审核者权限隔离、`not_run` 原因必填及 `390×844` 窄屏适配。该浏览器验收独立于 Vitest 单测覆盖率与无头单元 CI 作业。

### 接口与交付检查

以下区分代码检查依据和交付时要执行的动作。此表不声明已制作归档、恢复服务器或调用付费模型。

| 检查项 | 判定条件 | 核对入口 |
| --- | --- | --- |
| 两层 RBAC、403 与会话撤销 | `developer` 禁审，`reviewer` 禁分析、重试、解读、导入、生成概览、Git 写入和项目维护，`viewer` 禁共享项目写入。管理员重置密码立即撤销全部旧 `LoginSession`。 | [权限与会话测试](../backend/tests/test_option_b_apis.py) |
| 审核冻结与 409 | 读取详情零模型调用。已审核任务 `/explain` 拒绝，调用中出现审核时数据库条件更新也拒绝。`/retry` 新建关联任务。 | `test_review_during_model_call_also_freezes_snapshot`，`test_ai_change_retry_preserves_reviewed_snapshot_and_inputs` |
| 四态审核与 422 | `passed`、`failed`、`blocked`、`not_run` 均要求非空 `test_notes`。`partial` 属于分析或覆盖率状态，作为 `test_status` 会被拒绝。界面和导出均标注「手动记录，平台未执行」。 | [ReviewInput 与 create_review](../backend/app/main.py)、[审阅组件](../frontend/src/components/ReviewView.vue) |
| 检查聚合与 XXE 防护 | 支持 Cobertura、JaCoCo、coverage.py、Vitest/Istanbul 和自定义 JSON。拒绝含 `<!DOCTYPE` 或 `<!ENTITY` 的 XML。`not_imported`、`revision_mismatch`、`not_applicable`、`partial`、`matched` 分开，缺失值不能显示成 0%。 | [覆盖率服务测试](../backend/tests/test_coverage_service.py)、[检查组件测试](../frontend/tests/ChecksView.test.ts) |
| 离线导出 | `schemaVersion="impact-trace-export-v1"`，零模型调用。移除 `repository_path`、本机绝对路径，遮蔽 `sk-`、`Bearer`、`AIza`、`ghp_`、`api_key=` 等凭据。 | [导出测试](../backend/tests/test_export_service.py)和接口导出用例 |
| Git 并发和读取 | `show`、`diff-tree`、`diff` 禁外部 diff 与 textconv，提交覆盖 `core.hooksPath`，同进程按仓库路径用 `RLock` 串行写入。 | [Git 测试](../backend/tests/test_git_service.py) |
| 运行时隔离 | Node 22 只负责编译。Python 3.13 镜像仅安装 runtime 和 analysis 清单，不装 pytest。空代理取消设置，跨机配置 `IMPACT_PUBLIC_URL`。 | [Dockerfile](../Dockerfile)、[Compose](../compose.yaml)、[备份恢复](server-deployment.md) |
| 许可、源码与敏感数据 | 保留 [MIT LICENSE](../LICENSE)（2026 Impact-Trace-LLM）。复核合入后从已确认提交用 `git archive` 出包，检查包内文档和许可。 | [打包说明](../README.md) |
| 禁止进入交付包 | `data/local/`（数据库、演示凭据及可能保存的模型 API Key）、`.env`、`tmp/`、`reports/generated/`、`.venv/`、`frontend/node_modules/`。数据库与工作副本备份另行保管。 | [项目现状](project-status.md) |
