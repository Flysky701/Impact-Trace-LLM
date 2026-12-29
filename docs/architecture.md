# Option B 工作台架构

[App.vue](../frontend/src/App.vue) 和 [FastAPI 入口](../backend/app/main.py) 组成同源 Web 应用。Vue 3、TypeScript、Vite 负责界面，Python 3.13 在请求内完成 Git 读取、静态分析、可选模型调用与持久化。SQLAlchemy 2.x 连接 SQLite。目标仓库保留在受限目录中，数据库存任务和可复查结果。

## 从浏览到审核

```text
浏览器 → FastAPI 会话、项目权限与版本校验 → git_service
                                             ↓
                      Python AST 或 Kotlin Tree-sitter 快照
                       ↙                              ↘
     topology_builder 单版本拓扑             repo_analyzer 双版本差异
               ↓                          ↓                 ↘
        repo_topologies           analysis_tasks      可选模型解读
                                          ↓
               coverage_reports → 检查聚合 ← review_records
                                          ↓
                              页面 / Markdown / JSON
```

### API 清单

按 HTTP 方法与路径计，[main.py](../backend/app/main.py) 定义 **61 个 `/api/...` 接口**。构建目录存在时挂载 `/assets` 并注册同源 SPA 入口 `GET /`，合计 **62 个路由装饰器**。不计框架自动文档、挂载和中间件。下表中 `P` 表示 `/api/projects/{project_id}`。

| 分组 | 数量 | 入口与用途 |
| --- | ---: | --- |
| 会话与系统 | 18 | 健康、`/api/auth/*`、审核者、配置、可分配账号、本机切换、管理员账号与项目初始化、`/api/ai/status`、`/api/settings/llm` 及测试和模型列表 |
| 项目与成员 | 7 | `/api/projects`、`P`、`P/members`，创建、读取、编辑及成员增删 |
| Git 与文件 | 13 | `P/refs`、提交列表与详情、`P/git/*`、`P/files`、`P/source`、`P/source/pdf` |
| 概览与架构 | 3 | `P/overview`、`P/overview/generate`、`P/topology` |
| 覆盖率 | 2 | `GET` 和 `POST P/coverage` |
| 分析和审核 | 8 | `P/analyses` 列表与创建，详情、重试、检查、导出、原地解读、追加审核 |
| 便签 | 4 | `P/notes` 列表与创建、单条更新和删除 |
| 问答 | 6 | `P/ask`、`P/chats` 列表与新建、会话读取与删除、`P/chats/messages` |

### 任务与检查接口

| 方法与路径 | 读取或写入的证据 |
| --- | --- |
| `POST /api/projects/{project_id}/analyses` | `pull_request`、`commit_compare` 或 `ai_change`，创建任务并返回详情。 |
| `GET /api/projects/{project_id}/analyses/{task_id}` | 已存分析及追加审核，不触发模型。 |
| `POST /api/projects/{project_id}/analyses/{task_id}/explain` | 对未审核的静态报告原地生成解释。已有审核或静态分析失败时返回 409。 |
| `POST /api/projects/{project_id}/analyses/{task_id}/retry` | 复用原输入创建关联任务，可覆盖 `use_llm`。 |
| `POST /api/projects/{project_id}/coverage` | 解析提交与报告内容，保存来源、采集时间、范围及逐文件数据。 |
| `GET /api/projects/{project_id}/analyses/{task_id}/checks` | 汇总版本匹配、变更行、已有测试、建议及诊断。 |
| `POST /api/projects/{project_id}/analyses/{task_id}/reviews` | 追加审核意见、结论和人工测试记录。 |
| `GET /api/projects/{project_id}/analyses/{task_id}/export` | 查询参数 `format=markdown`（默认）或 `format=json`，离线脱敏导出。 |

### 数据与迁移

[models.py](../backend/app/models.py) 定义 **14 张业务表**。图的节点和边在分析时组织成内存结构，拓扑和任务结果以 JSON 持久化。

| 归属 | 表 | 关键数据 |
| --- | --- | --- |
| 身份与设置 | `users`、`sessions`、`system_settings`、`model_budgets` | 账号、登录令牌摘要、模型设置与用量预算 |
| 项目 | `projects`、`project_members` | 仓库路径、所有者、审核者与显式成员权限 |
| 结构 | `repo_overviews`、`repo_topologies` | `overview_json`、`topology_json`。固定拓扑按项目及解析后的 SHA 缓存，`WORKTREE` 绕过拓扑缓存，活动便签计数读取时叠加。 |
| 分析与审阅 | `analysis_tasks`、`coverage_reports`、`review_records` | 输入与双版本、`result_json`、覆盖率逐文件数据、追加式审核 |
| 上下文 | `maintenance_notes`、`chat_threads`、`chat_messages` | 关联对象的便签、项目内个人会话及消息版本元数据 |

SQLite 初始化读取 `PRAGMA table_info(analysis_tasks)`，仅为缺失列执行 `ALTER TABLE ... ADD COLUMN`，补齐 `parent_task_id`、`error_message`、`llm_meta_json`、`raw_log_source`、`missing_stages`。旧便签表也按列检查。读取旧任务时补诊断默认值和空测试列表。部署前保留[卷备份](server-deployment.md)。

## 快照、控制流和影响

1. **比较基准**。[git_service.py](../backend/app/git_service.py) 将引用解析为 SHA。双提交直接比较 base 和 head。站内 PR 固定目标尖端 `base_tip_sha`、共同祖先 `base_sha` 和来源 `head_sha`，以共同祖先为旧图及文件差异基准。工作区预审保留 `head_sha="WORKTREE"`，记录当时分析结果，之后工作区源码仍可变化。
2. **解析分派**。[repo_analyzer.py](../backend/app/repo_analyzer.py) 按仓库配置和文件特征选择语言。两版分别读取。单个分析文件超过 2 MiB 跳过并记录 `diagnostics.skippedFiles`。Python 最多 2,000 个文件，Kotlin 读源上限 5,000 个。解析失败路径归入 `parseErrorFilePaths`。`unresolvedCallCount` 给出两版总数，`unresolvedCalls` 仅返回前 50 条。
3. **Python AST**。[python_graph.py](../backend/app/python_graph.py) 从最早装饰器行开始计算函数指纹，`_owned_nodes` 统计本作用域调用时跳过嵌套函数、异步函数和内部类，避免扁平遍历误归属。控制流覆盖 `if/else`、`for/while`、`try/except/finally`、`return/raise/break/continue`。`match`、`with`、推导式、嵌套定义与深层语句按折叠规则处理。Python lambda 保留在所在表达式，未单建回调执行图。
4. **Kotlin Tree-sitter**。[code_graph.py](../backend/app/code_graph.py) 保存 `buildFiles` 源文，生成 Gradle 变更补丁，处理条件、`do-while`、异常分支等。`when` 和 lambda 等复杂结构标注折叠边界。提取 Android/Room 实体字段与外键，不执行 Gradle 或推断协程调度顺序。
5. **流程差异**。`analyze_change` 按符号身份配对，同文件签名变化可按唯一限定名回退。最多选 10 个变更的非测试函数。每个 `flowComparisons` 条目包含兼容字段 `beforeSteps` / `afterSteps` 和 `flowGraph`。`_control_flow` 用实际分支、回边、异常与退出连接生成 base/head 节点和边。`_align_nodes` 标记 `exact`、`ambiguous`、`unmatched`，可配对项有 `matchedId`。旧侧 `modified` / `deleted` 标红，新增信息挂在 `addedAfterNotes`。每版提供 `collapsedComplexSyntax`，图级提供 `ambiguousCount` 和比较端点、标签、条件后的 `hasEdgeChanges`。
6. **影响传播**。`_candidate_callers` 在各版调用图上独立反向 BFS。变更根入队，`visited` 起初为空，按起点和调用者去重，排除自环与路径内循环。因此另一个有变更的调用者仍能以 `alsoChanged=true` 出现。`_impact_radius` 按身份合并，短路径优先，等距优先 head。影响项及其锚点均有 `revision`，禁止用两版边串出路径。最大深度 **3**、最多 **25** 个受影响符号，实际超限才返回 `diagnostics.truncated=true`、`truncationReason` 与顶层 `status="partial"`。
7. **独立测试证据**。`result["existingTests"]` 按 `changed_test` 或 `static_call` 记录定义路径、行、版本，`status="not_run"`。建议测试来自解释区，不会替换静态线索。动态转发如 `TinyDB.__getattr__` 无法可靠解析，详见[案例 B](sample-validation.md)。

## 拓扑与渲染

[topology_builder.py](../backend/app/topology_builder.py) 聚合 L1 模块、L2 子模块和 L3 核心文件，每个子模块选至多 12 个核心文件。保留兼容聚合边，并在 `semanticEdges` 按 `kind` 区分 `import`、`call`、`build`、`foreignKey`，用 `anchors` 打开源码。数据模型按主键优先返回至多 20 个字段、总数和已知 `onDelete`。卡片预览前 4 个字段，抽屉列出全部返回字段及入向、出向约束。

早期草案的 Cytoscape.js 已替换为 **Dagre + SVG**。只引入布局能力可减轻图形依赖的包体负担。`TopologyCanvas` 和 `FlowDiffCanvas` 由 Vue 响应式渲染 SVG 文本、角标、虚线、旁注与可聚焦元素，直接沿用页面样式和键盘事件，避免维护 Canvas 坐标命中检测与另一套样式。两个组件使用相同的缩放交互思路，流程双图共享缩放并用 `matchedId` 联动高亮。详见 [ADR-0001](adr/0001-mvp-technology.md)。

## 权限、并发与不可变报告

- `current_user` 读取会话，管理员重置密码时删除该用户全部 `LoginSession`。`admin`、`user`、`developer`、`reviewer` 和项目所有者、`maintainer`、`collaborator`、`viewer` 两层共同决定权限。`owner_id` 对应维护权限。`developer` 禁审，`reviewer` 禁研发与项目管理，`viewer` 不得写入共享项目数据。细则见[权限表](requirements.md)。
- 写请求检查 `X-Requested-With: ImpactTrace` 及存在的 Origin，server 模式 Host 必须匹配公开地址。Git 的 `show`、`diff-tree`、`diff` 均带 `--no-ext-diff --no-textconv`。`create_commit` 覆盖 `core.hooksPath` 禁用本地钩子。写操作按规范化仓库路径获取进程内 `RLock`，不提供跨进程互斥。
- `GET /api/projects/{project_id}/analyses/{task_id}` 读取已存任务与审核，永不请求模型。`POST /explain` 先查审核，再用数据库条件更新原子检查仍无审核，任一检查失败返回 409。`POST /retry` 重用原始输入引用并重新解析，生成带 `parent_task_id` 的新任务，旧审核不迁移。
- `POST /reviews` 追加 `review_records`。`passed`、`failed`、`blocked`、`not_run` 都要求非空 `test_notes`，空白返回 422。页面和导出标注「手动记录，平台未执行」。检查结果随项目已导入的同版报告更新，和冻结的分析内容分开。

## 模型、问答与导出

[llm_service.py](../backend/app/llm_service.py) 支持 OpenAI 兼容协议（含 DeepSeek）、Anthropic、Gemini，使用 API Key 和可自定义的 Base URL。`call_llm` 默认 HTTP 超时 65 s。服务器仅管理员可配置，本机另允许 `user`、`developer`。成功解读的 `metadata` 记录 `promptVersion`、`latencyMs`、`usage`、`droppedAnchorsCount`。`sanitize_anchors` 静默过滤非法路径与行号，有文件行数时剔除越界起行、裁剪越界终行，每组最多 6 条。基于已存报告原地解读只掌握路径，没有完整文件行数。

变更解读调用或格式异常时保留静态结果，落库 `llm_status="failed"`、`status="partial"`。创建时未配置密钥可返回 `not_configured`，未请求为 `not_requested`。问答按项目与用户查会话，将所选版本解析后，仅取同一提交或未绑定版本的最近 6 条历史消息。

[coverage_service.py](../backend/app/coverage_service.py) 接受 Cobertura、JaCoCo、coverage.py、Vitest/Istanbul 和自定义 JSON，拒绝含 `<!DOCTYPE` 或 `<!ENTITY` 的 XML。`GET /checks` 匹配目标提交并计算 0..100 百分数，缺失时保留空值，五态见[产品设计](product-design.md)。[export_service.py](../backend/app/export_service.py) 为 `GET /export?format=markdown|json` 汇总已存报告、当前检查与审核，零模型调用。`schemaVersion="impact-trace-export-v1"`，删除 `repository_path`，遮蔽绝对路径和常见凭据。
