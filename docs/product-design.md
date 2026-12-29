# Git 代码审阅工作台设计

开发者从一个项目和一组版本开始，审核者从一份固定报告开始。两人都能沿证据回到源码。页面分别展示代码差异、静态影响、模型解释和人工判断，避免把模型建议当成执行结果。

## 工作台导航

[App.vue](../frontend/src/App.vue) 负责项目、当前视图、报告和源码定位。下表左列采用界面实际文字。

| 仓库视图 | 主组件 | 可完成的操作 |
| --- | --- | --- |
| 架构拓扑 | [OverviewView](../frontend/src/components/OverviewView.vue)、[TopologyCanvas](../frontend/src/components/TopologyCanvas.vue) | 项目概览、L1 模块 → L2 子模块 → L3 核心文件、数据模型、从影响查看架构 |
| 代码仓库 | [CodeExplorerView](../frontend/src/components/CodeExplorerView.vue) | 固定 SHA 的文件树、路径筛选、行范围高亮、源码与 Markdown / HTML / PDF 预览 |
| 提交与分支 | [GitWorkspaceView](../frontend/src/components/GitWorkspaceView.vue) | Git 工作区状态、创建分支、查看暂存与未暂存差异、暂存或取消暂存、提交与历史，从工作区发起预审 |
| 合并请求 | [ReviewView](../frontend/src/components/ReviewView.vue) | 变更审阅与影响分析，含站内 PR、固定双提交和 AI 修改记录、历史读取和重试 |

右上角「问答与批注」打开 [ContextDrawer](../frontend/src/components/ContextDrawer.vue)。[AdminAccessModal](../frontend/src/components/AdminAccessModal.vue) 为管理员提供账号与权限管理，为项目维护者提供成员管理。[LlmSettingsModal](../frontend/src/components/LlmSettingsModal.vue) 配置全站协议、Base URL、API Key 和模型。服务端只向管理员开放配置，本机另向 `user` 和 `developer` 开放。

## 结构阅读与回源

- 拓扑优先展示 `semanticEdges`。导入、调用、构建和外键边的方向均由 `kind` 解释。点击带 `anchors` 的边打开该版本源码。潜在影响从被改动对象反查调用者，与调用箭头方向相反。
- 数据模型卡片预览前 4 个字段。抽屉展示接口返回的全部字段（每实体最多 20 个）和“展示数 / 总数”，列出引用其他实体、被其他实体引用的外键及可用的 `onDelete` 约束。
- 源码跳转使用对应侧 SHA、路径和行范围。文件树截断时明确提示，筛选仅涵盖已加载文件。文本源码上限 1 MiB，PDF 预览上限 16 MiB。分析时 2 MiB 的单文件限制另计。
- 项目级问答按会话保存。审阅页默认绑定当前报告 `head_sha`，源码焦点带选定版本与行号。服务端只选该用户、该项目、该线程内同一解析后提交或未绑定版本的最近 6 条消息进入历史上下文。可写用户还可关联维护便签。

## 新建分析

| 模式 | 输入方式 | 报告的比较依据 |
| --- | --- | --- |
| `pull_request` 站内 PR | 选择目标和来源。在 server 模式，有研发权限且 `has_origin` 为真时可同步远端分支。无 origin 可选择本地版本。 | 显示 `base_tip`（`base_tip_sha`）、`merge-base`（`base_sha`）、`head`（`head_sha`）。共同祖先与来源提交决定旧图和补丁。 |
| `commit_compare` 固定双提交 | 从列表选择或输入完整、短 SHA。也可点「工作区预审（HEAD → WORKTREE）」。 | 两提交直接对比，相同时生成无变更报告。预审读取当前工作区，之后可能变化。 |
| `ai_change` AI 修改记录 | 标题、原始要求 `user_prompt`、固定前后 SHA，可选 `raw_log`、`raw_log_source`、`missing_stages` 和 `use_llm`。 | 原始材料单列，缺失则如实说明。可选解释来自事后分析，不能代填操作过程。 |

远端同步执行 `fetch`，不合并分支。工作台不接收 GitHub/GitLab PR 评论和 Webhook。审核者不能新建分析、发起重试或原地解读。更细的按钮和接口权限见[需求规格](requirements.md)。

## 变更详情五个分栏

| 分栏 | 重点信息和行动 |
| --- | --- |
| 影响与总览 | 区分实际变更和可能受影响的调用者，查看路径、版本、距离及「自身也有改动」徽章。可回到架构或源码。 |
| 前后流程图 Diff | 逐个选择变更函数，查看节点、条件、跳转与退出路径。旧记录缺图时保留步骤对照。 |
| 检查与覆盖率 | 导入或核对目标仓库报告，区分已有测试与模型建议，查看解析、截断与未解析调用。 |
| 文件差异 | 对照版本和文件补丁，删除项从旧版定位，新增项从新版定位。 |
| 审核与测试 | 查看历史意见与作者时间，填写结论、非空意见、测试状态和说明。界面与导出均标「手动记录，平台未执行」。 |

### 如何读流程图

[FlowDiffCanvas](../frontend/src/components/FlowDiffCanvas.vue) 使用 Dagre + SVG。角标区分 `entry`、`branch`、`loop`、`try`、`call`、`action`、`return`、`exit`。点击或用 Enter / 空格打开对应版本源码。模糊对应与折叠语法有独立提示。

| 模式 | 阅读方式 |
| --- | --- |
| `compare` 前后对照 | 双图共享缩放、适配和布局方向。任意一侧悬停或选中节点，按 `matchedId` 双向同步高亮，同时保留变更样式。 |
| `old_marked` 旧图标红 | 旧侧修改和删除标红，删除项使用红色虚线。`addedAfterNotes` 气泡在旧节点旁说明后续新增内容，不把新节点画入旧路径。 |
| `base_raw` 原始旧图 | 隐藏差异标记、旁注和配对提示，保留原有路径、标签及折叠语法说明。 |

图反映受支持语法的静态控制流。FR-23 的多场景自动活动图未纳入。历史[静态设计原型](prototype/review.html)的人工活动编排仅作设计记录。

### 如何读检查结果

[ChecksView](../frontend/src/components/ChecksView.vue) 支持上传或粘贴 Cobertura XML、JaCoCo XML、coverage.py JSON、Vitest/Istanbul `coverage-final.json` 和自定义 JSON。选择自动识别即可按内容解析。导入时核对目标提交、来源与范围。检查页使用 0..100 百分数，平台自身 CI 覆盖率见[测试方案](testing-plan.md)。

| 状态 | 页面含义 |
| --- | --- |
| `not_imported` | 项目未导入报告，指标为空。 |
| `revision_mismatch` | 没有匹配 head 的报告，展示版本差异，不套用其他提交的指标。 |
| `not_applicable` | 有同版报告，但无可统计的变更可执行行，可读整体指标。 |
| `partial` | 部分变更源码文件缺失，列出缺失路径，变更指标仅覆盖已匹配范围。 |
| `matched` | 使用匹配版本的报告，显示整体行、分支和变更可执行行覆盖率。无分支数据时保留空值。 |

未覆盖变更行按钮直达 head 的具体行。仓库已有测试标注“未执行 · 静态关联”，按 `changed_test`、`static_call` 显示来源。模型建议新增或补充的测试独立展示。诊断列出解析失败、跳过文件、截断原因及可展开的未解析调用（总数和至多 50 条明细）。

## 状态与留痕

列表和详情分别显示分析、模型、审阅徽章。`developer` 不能提交审核。`passed`、`failed`、`blocked`、`not_run` 均须填写 `test_notes`，未执行须说明原因。审核追加后禁止原地更新解读，`/explain` 返回 409。重试走 `/retry`，新任务显示「重试自」及 `parent_task_id`，可返回原任务。Markdown 与 JSON 导出读取已存结果和当时的检查、审核记录，不请求模型。
