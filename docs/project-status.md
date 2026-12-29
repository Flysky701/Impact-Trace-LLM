# Option B 项目现状与交付说明

基于 Option B 终版实现整理。正式工作台已覆盖 F1～F10 的限定范围，逐条交付状态见[验收证据总表](verification-evidence.md)。以下区分正式源码、实测基线与独立实验归档。

## 应从哪里开始

| 路径 | 定位 |
| --- | --- |
| `frontend/src/` | 正式工作台前端源码。[App.vue](../frontend/src/App.vue) 挂载「架构拓扑」「代码仓库」「提交与分支」「合并请求」四个主视图，以及 `ContextDrawer`、`AdminAccessModal`、`LlmSettingsModal`。 |
| `backend/app/` | Python 3.13、FastAPI、SQLAlchemy 2.x、SQLite。[main.py](../backend/app/main.py) 有 61 个 API 路由，加同源 `GET /` 共 62 个装饰器。[models.py](../backend/app/models.py) 定义 14 张业务表。 |
| `docs/prototype/` | 早期静态设计原型 [v0.2](prototype/index.html) / [v0.4](prototype/review.html)，仅保留作设计演进记录。 |
| `frontend/demo/` | 早期 [Kotlin 离线实验查看器](../frontend/demo/index.html)，配套 [analysis/profiles/limingjie.json](../analysis/profiles/limingjie.json)，仅保留作离线实验记录。 |

## 已交付范围

| 功能组 | 当前行为 | 验证入口 |
| --- | --- | --- |
| F1–F3 身份、项目与版本 | 账号与项目成员两层授权。项目可修改审核者，管理员重置密码会撤销旧会话。固定版本预览、Git 工作区和服务器远端分支同步可用。 | [权限规则](requirements.md)、[部署](server-deployment.md) |
| F4–F6 解析、差异与影响 | Python AST、Kotlin Tree-sitter 正式接入。站内 PR、固定比较、工作区预审和 AI 修改记录复用分析引擎。两版独立反向传播，深度 3、最多 25 项。 | [引擎实现](../backend/app/repo_analyzer.py)、[案例 B](sample-validation.md) |
| F7 结构与可视化 | Vue 3、TypeScript、Vite 和 Dagre + SVG。分层拓扑、数据模型、语义边和逐函数控制流 Diff 支持源码回查。 | [产品设计](product-design.md) |
| F8 模型解释 | API Key 接入 OpenAI 兼容服务（含 DeepSeek）、Anthropic、Gemini 和自定义 Base URL。解释异常时保留静态报告，问答会话按快照过滤。 | [模型服务](../backend/app/llm_service.py)、[架构说明](architecture.md) |
| F9–F10 审核和历史 | 分区展示已有测试与模型建议。覆盖率按提交导入并返回五态。审核追加后冻结原地解释，重试关联父任务。详情和脱敏导出零模型调用。 | [接口用例](../backend/tests/test_option_b_apis.py)、[课程演示](demo-scenario.md) |

固定拓扑与分析结果以 JSON 缓存或持久化。旧 SQLite 自动补齐任务新列。`WORKTREE` 可用于预审，正式复核应保留可解析的两个提交。测试结论统一标「手动记录，平台未执行」。

## 哪些证据可以复查

- **自动化基线**。后端 211 passed，行 94.75%、分支 87.54%。前端构建及 8 个文件的 101 项单测通过，行 91.27%、分支 82.05%。CI 通过标准库脚本分别检查行覆盖率 ≥75%。[测试方案](testing-plan.md)保留命令和分母。
- **浏览器验收**。`frontend/` 下 `npm run test:e2e` 通过自包含 Playwright 测试在独立端口（默认 `18765`）自动拉起隔离后端、临时 SQLite 与临时 Git 仓库，覆盖双角色闭环、拓扑下钻、固定双提交影响与 `alsoChanged`、`FlowDiffCanvas` 三模式、`ChecksView` 覆盖率导入与测试分区、脱敏导出、`ai_change` 录入、审核者权限与 `not_run` 原因必填及 390×844 窄屏适配（零依赖共享 `data/local/`）。
- **TinyDB B**。`8a2dc204 → 76d21d26` 的实测输出仅 1 条 `Table.update → Table.upsert`，标记 `alsoChanged=True`。作用域剪枝已排除 `Table.update_multiple` 误报。`TinyDB.__getattr__` 等动态转发不能静态精确解析，未解析调用总数和明细分开显示。
- **第五章任务一**。以 `ab9b07e` 为基准的 Codex 三轮便签实验有独立归档。`e2626938…` 不在当前主仓对象库。工作台支持录入要求、日志来源和缺失阶段，未将批量接口算入当前路由。

## 明确保留的边界

未纳入 E3 误报与遗漏反馈、E4 历史报告并排比较、FR-23 多场景自动活动图、TypeScript / JavaScript 解析、外部 GitHub/GitLab PR 同步及 Webhook。E8 已复用固定 SHA 拓扑，仍无通用增量索引。FR-24 支持识别到的实体和外键，未实现通用 schema 差异。平台不自动执行目标仓库测试。详见[后续范围](roadmap.md)。

## 安全交付

**源码交付必须使用 `git archive`**，从已复核且包含最新文档的提交生成干净归档。不要直接压缩工作目录。`HEAD` 不包含未提交的修改和新文件，归档前先确认所选提交包含 `docs/verification-evidence.md` 与 `LICENSE`。

```sh
git archive --format=zip --prefix=Impact-Trace-LLM/ --output=../Impact-Trace-LLM.zip HEAD
```

严禁打包 `data/local/`（含 SQLite 数据库、演示凭据及可能保存的模型 API Key）、`.env`、`tmp/`、`reports/generated/`、`.venv/`、`frontend/node_modules/`。归档只读取 Git 跟踪内容，交付前仍须确认这些路径未被跟踪。

保留根目录 [MIT LICENSE](../LICENSE)（2026 Impact-Trace-LLM）。数据库备份、模型配置及实验归档与源码包分开保管。
