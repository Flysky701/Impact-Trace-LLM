# 文档索引

本目录保存设计、实施与交接文档。代码是唯一事实来源，文档与实现不一致时以源码为准；发现漂移请提 PR 修正，而不是在文档里留“TODO”。

## 按读者

| 你想做什么 | 从这里开始 | 大约用时 |
| --- | --- | --- |
| 第一次把项目跑起来 | [README 快速开始](../README.md#快速开始) → [本机启动与开发](local-development.md) | 20 分钟 |
| 部署到团队服务器 | [服务器部署](server-deployment.md) → [配置项](../README.md#配置项) | 30 分钟 |
| 接手继续开发 | [项目现状](project-status.md) → [概念架构](architecture.md) → [接口文档](api.md) | 1 小时 |
| 了解为什么这么做 | [ADR 索引](adr/README.md) → [产品设计](product-design.md) | 40 分钟 |
| 准备课程演示 | [演示脚本](demo-scenario.md) → [原型 v0.4](prototype/review.html) | 30 分钟 |
| 复现测试与覆盖率 | [测试方案](testing-plan.md) → [本机启动与开发](local-development.md#验证) | 20 分钟 |

## 全部文档

| 文档 | 内容 | 维护状态 |
| --- | --- | --- |
| [接口文档](api.md) | 鉴权、权限模型、核心端点、错误码、调用示例 | 跟随 `main.py` 更新 |
| [项目现状](project-status.md) | 按 F1～F10 区分已实现、实验与原型 | 交接时更新 |
| [项目定位](project-brief.md) | 背景、目标、范围与待澄清问题 | 稳定 |
| [本机启动与开发](local-development.md) | 依赖安装、账号初始化、启动与测试命令 | 跟随脚本更新 |
| [首版实施方案](implementation-plan.md) | 技术栈、页面流程、模块与实施顺序 | 稳定 |
| [样例验证](sample-validation.md) | TinyDB 固定提交与实验结果 | 稳定 |
| [测试方案](testing-plan.md) | 覆盖率口径、关键测试与验收 | 稳定 |
| [需求规格](requirements.md) | 核心范围、流程图差异、指标与问答边界 | 稳定 |
| [产品设计](product-design.md) | 页面结构、前后流程对照、图形语义 | 稳定 |
| [概念架构](architecture.md) | 逻辑模块、数据流与图谱建模草案 | 部分被实现取代，见 ADR-0002 |
| [技术选型](technology-evaluation.md) | 评估维度与决策方式 | 稳定 |
| [架构图设计参考](diagram-research.md) | 外部来源与采用方式 | 稳定 |
| [阶段计划](roadmap.md) | 里程碑、扩展优先级与验收条件 | 按迭代更新 |
| [课程演示脚本](demo-scenario.md) | 8～10 分钟演示主线 | 稳定 |
| [服务器部署](server-deployment.md) | Docker 部署与首次使用 | 跟随 compose 更新 |
| [架构决策记录](adr/README.md) | 关键技术决策与取舍 | 逐条追加 |
| [仓库审阅原型 v0.4](prototype/review.html) | 固定案例的静态交互原型 | 冻结 |
| [早期流程原型 v0.2](prototype/index.html) | 早期页面安排 | 冻结 |

## 约定

1. 文档与代码同仓库、同分支，改代码时同步改对应文档，并在同一个 PR 里提交。
2. 相对链接必须指向仓库内真实存在的文件；`scripts/check_docs.py` 在 CI 中检查。
3. 决策类内容写进 `adr/`，不要散落在设计文档里；被新决策替代时保留旧记录并注明替代关系。
4. 面向使用者的变化写入 [CHANGELOG](../CHANGELOG.md)，不写实现细节。
