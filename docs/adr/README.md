# 架构决策记录

| 编号 | 决策 | 状态 |
| --- | --- | --- |
| [0001](0001-mvp-technology.md) | Option B 工作台技术基线，含双语言静态分析、版本隔离、JSON 持久化、模型接入与图形渲染 | 已接受，已按正式实现核对 |

## 图形决策摘要

早期草案的 Cytoscape.js 已替换为 **Dagre + SVG**。Dagre 负责布局，减轻图形依赖的包体负担。Vue 响应式渲染 SVG 文本、角标、虚线和旁注，以 DOM 焦点与键盘事件定位源码，避免 Canvas 命中检测和样式割裂。`TopologyCanvas` 与 `FlowDiffCanvas` 采用一致的缩放操作，流程双图共享缩放并同步高亮匹配节点。依据见[组件实现与取舍](../technology-evaluation.md)。

## 维护方式

新增决策时复制[决策模板](0000-template.md)，从 `0002` 递增编号。写明背景、候选、取舍、验证依据和复评条件。若替代既有方案，保留历史关系并同步[架构说明](../architecture.md)及[验收证据总表](../verification-evidence.md)。
