# Option B 技术选型与验证依据

课程要求在单人、一个月以内的范围里交付可演示 Web 工作台。选择依据是能否从固定版本重现差异、追到源码、明确分析盲区并支持双角色复核。以下按正式代码记录决定，具体行为见[架构说明](architecture.md)。

## 选型矩阵

| 问题 | 落地方案 | 收益与局限 | 核对入口 |
| --- | --- | --- | --- |
| 如何让审阅可重复 | Git 命令行解析 SHA、merge-base 和文件补丁 | 不依赖托管平台。工作区预审可变化，正式签收用提交对。 | [Git 服务](../backend/app/git_service.py) |
| 如何提取调用和流程 | Python AST 与 Kotlin Tree-sitter | 保留词法范围、源码位置和候选关系。类型分派、反射、协程调度仍有缺口。 | [引擎测试](../backend/tests/test_analysis_engine.py) |
| 如何保存快照与业务状态 | Python 3.13、FastAPI、SQLAlchemy 2.x、SQLite | 14 张业务表管理身份、项目、报告和审阅。JSON 存拓扑与任务结果，省去独立图服务。缓存不等于增量索引。 | [模型与增量补列](../backend/app/models.py) |
| 如何落地工作台 | Vue 3、TypeScript、Vite，同源部署 | 组件共享项目与版本，构建产物由 FastAPI 提供。 | [App.vue](../frontend/src/App.vue)、[前端依赖](../frontend/package.json) |
| 如何衡量变更证据 | 独立静态测试线索、目标仓库报告导入、人工审核 | 区分未执行、未导入与真实的 0%。平台不自动运行外部代码。 | [覆盖率服务](../backend/app/coverage_service.py) |
| 如何验证工程质量 | pytest、Vitest、Playwright 与标准库门禁 | 两端各自行覆盖率 ≥75%，另报分支；辅以独立隔离端口的自包含 Playwright 端到端测试。 | [测试方案](testing-plan.md) |

## 为什么改用 Dagre + SVG

早期草案的 Cytoscape.js 已替换为 **Dagre + SVG**。任务需要呈现控制流条件、删除虚线、节点角标和新增旁注，还要让键盘用户直接定位源行。后端已经给出节点、边、行号和匹配关系，前端主要需要布局计算。

- **依赖与表现**。`@dagrejs/dagre` 计算层次布局与走线，Vue 响应式生成 SVG 及卡片内容。只引入图布局能力便于减轻包体，未做同配置包体 A/B 测量，不给出虚构的节省比例。
- **交互与无障碍**。文本、角标、虚线与气泡可沿用 CSS 和 DOM 事件。焦点、键盘与鼠标操作指向同一源码对象，避免另写 Canvas 命中检测及分离样式。
- **组件证据**。[TopologyCanvas](../frontend/src/components/TopologyCanvas.vue) 和 [FlowDiffCanvas](../frontend/src/components/FlowDiffCanvas.vue) 均调用 Dagre。两者采用一致的缩放交互，流程双图共享缩放和布局方向，借助 `matchedId` 从任一侧同步高亮。对应[交互用例](../frontend/tests/FlowDiffCanvas.test.ts)覆盖单向配对、键盘回源、平移与缩放。
- **代价**。大量 SVG 元素增加布局与绘制成本。当前按层展示拓扑并限制单次流程图数量。只有代表性项目出现持续卡顿，才值得实测更大规模的绘制方案。

## 模型与数据边界

[模型适配器](../backend/app/llm_service.py) 使用 API Key，支持 OpenAI 兼容服务（含 DeepSeek）、Anthropic、Gemini 和自定义 Base URL。`call_llm` 默认超时 65 s。配置优先读系统设置，缺省使用环境预设。服务器仅 `admin` 可配置，本机 `admin`、`user`、`developer` 可配置。

变更解释输入包括要求、选取的文件补丁、流程、调用者与已有测试片段。`sanitize_anchors` 校验路径和行号，有文件行数时执行上界校验。模型调用或格式异常触发降级，静态图与既有测试保留。模型元数据可记录提示版本、耗时、用量与被丢弃的锚点数。

连接测试和生成请求可能外发内容并产生费用。演示可关闭模型，外部调用遵守代码授权和实际预算。适配器模拟测试验证协议和错误处理，不证明某个付费账号已经连通或解释一定准确。

## 结果如何解释

[案例 B](sample-validation.md)核对了同改调用者和嵌套作用域误报，仍有动态转发缺口。工程覆盖率用于评价平台测试范围，单例观察不推算全部仓库的召回率。扩展条件见[技术决策](adr/0001-mvp-technology.md)。
