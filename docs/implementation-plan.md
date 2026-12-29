# Option B 实施方案与交付核对

本页按实现依赖说明如何从仓库输入得到可审阅的报告。需求状态见[验收证据总表](verification-evidence.md)，未来工作见[路线图](roadmap.md)。

## 实施顺序与落点

| 阶段 | 实现路径 | 复核点 |
| --- | --- | --- |
| M0 会话与项目 | `bootstrap.py` 初始化账号，`main.py` 校验登录与项目范围。`App.vue` 选择项目，`AdminAccessModal` 管理成员。 | 本机可切换演示账号，服务器由管理员分配独立副本。项目可修改名称、说明和审核者。 |
| M1 单版本阅读 | `git_service.py` 固定 SHA，`python_graph.py` 或 `code_graph.py` 解析，`topology_builder.py` 输出拓扑。 | `OverviewView` 逐层下钻，从语义边进入 `CodeExplorerView` 的固定版本行范围。 |
| M2 变更分析 | `ReviewView` 发起站内 PR、双提交比较或 AI 修改记录。`repo_analyzer.analyze_change` 分别建立两版快照，输出文件、函数图、反向影响与已有测试。 | 案例 B 同时检查 `alsoChanged` 真阳性和嵌套作用域误报消除。多跳与循环用小型 Git 样例复核。 |
| M3 图形与检查 | `FlowDiffCanvas` 绘制节点与有向边。`ChecksView` 读取 `coverage_service.py` 的聚合结果和解析诊断。 | 旧图旁注、模糊对应、键盘回源、五态覆盖率及静态测试与建议分区。 |
| M4 模型与人工审核 | `llm_service.py` 请求可选解释，`ContextDrawer` 处理隔离问答。`review_records` 追加意见和测试说明。 | 失败可读静态结果，已审核原地解释返回 409。新任务通过 `parent_task_id` 关联。 |
| M5 交付与复现 | `export_service.py` 脱敏导出，CI 分别校验后端和前端，Compose 部署。 | 核对导出、MIT、测试分母、归档内容与独立实验材料。自包含 E2E 的脚本差异见[测试方案](testing-plan.md)。 |

## 技术落地

- Python 3.13、FastAPI 和 SQLAlchemy 2.x 在同一应用内完成同步分析。SQLite 有 14 张业务表。`repo_topologies` 按项目与 SHA 复用拓扑，`analysis_tasks` 保存结果 JSON。旧库通过 `PRAGMA table_info(analysis_tasks)` 查缺补列。
- Vue 3、TypeScript、Vite 构建同源工作台。早期草案的 Cytoscape.js 已替换为 **Dagre + SVG**。把图包职责收窄到布局，有助于减轻包体。Vue 响应式更新 SVG 文本、角标、虚线、旁注和键盘可聚焦元素，避免 Canvas 命中检测和两套样式维护。`TopologyCanvas` 与 `FlowDiffCanvas` 沿用相同的缩放操作，后者让双图共享缩放，以 `matchedId` 同步高亮。见 [ADR-0001](adr/0001-mvp-technology.md)。
- `GitWorkspaceView` 负责分支、暂存、取消暂存、提交和历史。服务器通过 PR 表单拉取 origin 分支。工作区预审与固定版本复核分开，关联重试会重新解析原始引用。

## 限制如何呈现

| 范围 | 约束及结果 |
| --- | --- |
| 源码和解析 | 文件树默认 1,000 项，可请求至多 5,000 项。文本预览 1 MiB，PDF 16 MiB。静态分析单文件超过 2 MiB 时跳过并给出原因。 |
| 控制流 | 每次最多展示 10 个变化的非测试函数，保留复杂语法折叠说明、匹配歧义及旧步骤字段。未实现 FR-23 多场景归纳。 |
| 调用传播 | 两版各自反向 BFS，最大深度 3、最多 25 个影响项。截断置 `partial` 并给原因。未解析调用保留总数和前 50 条。 |
| 证据范围 | 覆盖率按项目和目标 SHA 导入。静态线索一律未运行，审核时四种测试状态均需非空说明。 |
| 数据交付 | 只从确认后的提交用 `git archive` 出包。本机数据库、密钥、运行产物和依赖目录不能随源码交付。 |

[架构说明](architecture.md)列出接口和数据契约。[本机开发](local-development.md)与[服务器部署](server-deployment.md)分别说明两种启动方式。
