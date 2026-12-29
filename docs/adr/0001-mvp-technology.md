# ADR-0001 · Git 审阅工作台技术基线

**已接受，按 Option B 终版实现更新。** 原始决策日期为 2026-10-02。本记录保留早期候选与最终取舍。

## 背景与约束

单人课程项目要求一个月以内完成 Web 演示，覆盖开发与审核两类职责、10 个核心用户功能，前后端行覆盖率分别 ≥75%。主要问题是如何把一次提交的文件差异、函数控制流、可能受影响的调用者和审核记录放在同一组可复查版本上。

## 决定

| 范围 | 采用方案及原因 |
| --- | --- |
| 应用与版本 | Python 3.13、FastAPI、Git CLI。直接比较固定 SHA，站内 PR 比较 merge-base 到 head，另存目标尖端。 |
| 解析 | Python AST 与 Kotlin Tree-sitter 正式接入。保留版本、路径、行范围与解析缺口，不执行目标仓库测试。 |
| 影响传播 | base、head 各自做反向 BFS，按最短距离合并。保留 `alsoChanged`，深度 3、最多 25 项，实际截断时说明原因。 |
| 持久化 | SQLAlchemy 2.x 与 SQLite 管理 14 张业务表。弃用早期节点、边分表设想，`repo_topologies` 缓存拓扑 JSON，`analysis_tasks` 保存分析 JSON 与元数据。 |
| 模型 | API Key 配合 OpenAI 兼容协议（含 DeepSeek）、Anthropic、Gemini 及自定义 Base URL。变更解读可选，生成失败保留静态证据。 |
| 交付 | Vue 3、TypeScript、Vite 构建前端。Node 22 构建阶段与 Python 3.13 运行阶段分离。pytest 与 Vitest 分别统计整端业务源码。 |

### 图形方案的演进

早期草案的 Cytoscape.js 已替换为 **Dagre + SVG**。后端已经确定边语义、节点类型、版本和匹配。前端只需让 Dagre 布局，再由 Vue 响应式渲染 SVG 文本、角标、虚线及旁注。这有助于减轻图形依赖包体，并让焦点、键盘和点击复用页面 DOM 与样式，避免额外的 Canvas 命中检测和样式割裂。

[TopologyCanvas](../../frontend/src/components/TopologyCanvas.vue) 与 [FlowDiffCanvas](../../frontend/src/components/FlowDiffCanvas.vue) 采用一致的缩放交互，流程双图共享缩放，按 `matchedId` 联动高亮。组件各自持有视图状态。该决定依据交互需求和现有实现，未量化与早期候选的包体差值。

## 验证依据与后果

- [固定样例](../sample-validation.md)展示直接调用、作用域误报修复和动态分派缺口。[引擎测试](../../backend/tests/test_analysis_engine.py)覆盖循环、跨版本隔离及语法折叠。
- [图形测试](../../frontend/tests/FlowDiffCanvas.test.ts)检查八类角标、方向、缩放、键盘与新增旁注。[接口测试](../../backend/tests/test_option_b_apis.py)检查旧库补列、权限、审核冻结及关联重试。
- SQLite 适合当前单服务部署。Git 写锁仅在进程内按路径隔离。固定拓扑缓存不能替代增量分析，SVG 的大图成本通过分层控制。

当实际负载要求多进程写入、大仓库出现明确瓶颈或需要编译器级语义时，记录复现实验并另立 ADR。更多比较见[技术选型](../technology-evaluation.md)。
