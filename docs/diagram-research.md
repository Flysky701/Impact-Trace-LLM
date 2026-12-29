# 图形设计依据与实现核对

本页保留早期调研来源，并对照正式组件说明采用了哪些做法。参考资料不属于运行依赖。工作台的验收依据是[拓扑组件](../frontend/src/components/TopologyCanvas.vue)、[流程图组件](../frontend/src/components/FlowDiffCanvas.vue)与[固定案例](sample-validation.md)。

## 方法来源

| 设计参考 | 在工作台中的取舍 |
| --- | --- |
| [C4 Codebase Architecture](https://github.com/lmammino/c4-codebase-architecture-skill/blob/main/skills/c4-codebase-architecture/SKILL.md) | 先从代码证据确定抽象层。展示模块、子模块、核心文件，不把目录依赖解释为服务部署。 |
| [Diagramming](https://github.com/arjunprabhulal/agent-skills/blob/main/skills/docs/diagramming/SKILL.md) | 按问题选图。拓扑解释依赖，函数图解释控制流，影响路径表达反向传播。 |
| [LikeC4 DSL](https://github.com/likec4/likec4/blob/main/skills/likec4-dsl/SKILL.md) | 结构数据与视图分离。后端保存语义和锚点，前端按选中的范围计算布局。 |
| [DeepWiki-Open](https://github.com/AsyncFuncAI/deepwiki-open/blob/main/README.md) | 把问题、版本和代码依据放在同一项目上下文，使用抽屉保留审阅位置。 |

## 一张图能回答什么

| 读者问题 | 图与证据 | 解释边界 |
| --- | --- | --- |
| 哪个模块依赖这里 | `TopologyCanvas` 展示 L1/L2/L3 和 `semanticEdges`，带锚点的边可打开源码。 | `import`、`call`、`build` 语义不同，调用候选不能证明实际运行顺序。 |
| 数据表如何关联 | `foreignKey` 指向被引用实体，抽屉列出双向约束、可用的 `onDelete` 及最多 20 个字段。 | 卡片只预览前 4 个字段。没有声明依据时不补造关系。 |
| 一次变更如何改变执行路径 | `FlowDiffCanvas` 展示两版 CFG，联动匹配节点，比较条件、方向、端点，提供旧图标红和原始旧图。 | 新增旁注不改变旧路径。`ambiguous` 需要人工核对，折叠语法回源查看。 |
| 谁可能受到影响 | 从被修改的符号反查调用者，每条路径有版本和锚点。 | `Table.update → Table.upsert` 表示后者依赖前者。动态转发及跨版本拼接均不能作为确定边。 |

采用 Dagre + SVG 后，节点文字、角标、删除虚线和新增旁注由 Vue 管理，保留键盘定位与聚焦。颜色、线型、状态文字共同传达差异。交互测试见 [FlowDiffCanvas.test.ts](../frontend/tests/FlowDiffCanvas.test.ts) 和 [TopologyCanvasAndAdmin.test.ts](../frontend/tests/TopologyCanvasAndAdmin.test.ts)。

## 比较范围与图外证据

[Git 比较语义参考](https://docs.github.com/en/pull-requests/reference/branches)对应本项目的[站内 PR 处理](../backend/app/git_service.py)。PR 从共同祖先比较到 head，双提交直接比较指定两端。两版图、文件差异和源码定位要使用同一组实际基准。

[分支覆盖率参考](https://coverage.readthedocs.io/en/7.14.1/branch.html)说明为什么要单列行和分支。工作台另用目标版差异行与报告可执行行求交。图中存在路径不能证明该路径已经运行。

[早期 v0.4 原型](prototype/review.html)用人工整理的 TinyDB 场景探索活动分层。正式版本按入选变更函数生成 `flowGraph`，未交付 FR-23 的自动多场景归纳。详见[产品设计](product-design.md)和[技术决策](adr/0001-mvp-technology.md)。
