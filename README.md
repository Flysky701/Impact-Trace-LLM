# Impact-Trace-LLM

**基于 LLM 与代码知识图谱的软件变更影响平台**。开发者用 Git 版本发起分析，审核者沿控制流和反向调用链回到源码，核对已有测试、覆盖率和人工结论。未配置模型时也能浏览、分析、审核和导出。

[验收证据总表](docs/verification-evidence.md) · [课程演示脚本](docs/demo-scenario.md) · [本机开发](docs/local-development.md) · [服务器部署](docs/server-deployment.md) · [MIT 许可证](LICENSE)

## 快速开始

在 Windows PowerShell 中准备 Python 3.13、Node 22 和 Git。从仓库根目录运行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock -r backend/requirements-analysis.txt
Push-Location frontend
npm.cmd ci
npm.cmd run build
Pop-Location
.\scripts\start-local.ps1
```

访问 <http://127.0.0.1:8765>。演示账号 `admin`、`developer`、`reviewer` 的初始凭据见本机 `data/local/demo-credentials.txt`。脚本固定 `IMPACT_MODE=local`，保留 `data/local` 并复用已有 `.env` 的配置。按[本机说明](docs/local-development.md)接入完整历史的 TinyDB。

团队部署使用 `docker compose up -d --build`。**跨机访问必须设置 `IMPACT_PUBLIC_URL`**，例如在 `.env` 指定 `IMPACT_PUBLIC_URL=http://review.intra.example:8765` 并替换为实际浏览器地址，否则 Host 校验返回 400。服务器不生成演示账号。[管理员初始化、仓库分配与卷恢复](docs/server-deployment.md)

## 从项目到审阅报告

1. 在「架构拓扑」查看项目概览，沿模块、子模块、核心文件和数据模型下钻，点击带锚点的语义边打开「代码仓库」。支持固定 SHA 源码高亮与 Markdown、HTML、PDF 预览。
2. 在「提交与分支」查看 Git 工作区和历史，创建分支、暂存、取消暂存或提交。在「合并请求」新建站内 PR、双提交比较或 AI 修改记录。双提交模式也可预审 `HEAD → WORKTREE`。站内 PR 可在服务器同步 origin 分支。
3. 从「影响与总览」定位调用者，切换「前后流程图 Diff」的双图对照、旧图标红和原始旧图。结合「检查与覆盖率」与「文件差异」回查代码。右侧「问答与批注」按会话和快照限定历史上下文。
4. 审核者在「审核与测试」追加意见和必填测试说明。界面和导出标注「手动记录，平台未执行」。已有审核后禁止原地 AI 解读，重试创建关联任务。重开历史或导出脱敏 Markdown / JSON 不调用模型。

**示例**。TinyDB 的 `Table.update` 和 `Table.upsert` 都有修改。后者仍会出现在前者的影响范围内，标记「自身也有改动」。[固定案例 B](docs/sample-validation.md)列出源码位置、三张函数图、25 条未执行的测试线索及未解析的动态转发。

## 实现与验收

后端采用 Python 3.13、FastAPI、SQLAlchemy 2.x 和 SQLite，14 张业务表、61 个 API 路由。前端采用 Vue 3、TypeScript、Vite 和 Dagre + SVG。静态引擎支持 Python AST 与 Kotlin Tree-sitter。可选模型通过 API Key 接入 OpenAI 兼容服务（含 DeepSeek）、Anthropic 或 Gemini，支持自定义 Base URL。

| 平台实测基线 | 单测通过 | 行覆盖率 | 分支覆盖率 |
| --- | ---: | ---: | ---: |
| 后端 | 211 | 94.75% | 87.54% |
| 前端 | 101（8 个测试文件） | 91.27% | 82.05% |

[CI](.github/workflows/ci.yml) 使用 [check_coverage.py](scripts/check_coverage.py) 分别校验两端行覆盖率 ≥75%，同时报告分支覆盖率。端到端自包含浏览器验收（`npm run test:e2e`）与统计分母见[测试方案](docs/testing-plan.md)。

工作台不自动运行目标仓库测试，按提交导入外部覆盖率。E3 误报与遗漏反馈、E4 历史报告并排比较、FR-23 多场景自动活动图、TypeScript / JavaScript 解析、外部 GitHub/GitLab PR 同步及 Webhook 未纳入。静态分析无法精确还原反射和元编程转发，报告保留未解析调用。

## 目录定位

| 目录 | 用途 |
| --- | --- |
| `frontend/src/` | 正式工作台前端源码，视图状态和组件入口在 [App.vue](frontend/src/App.vue)。 |
| `backend/app/` | [FastAPI 入口](backend/app/main.py)、Git、双语言分析、模型、覆盖率、导出和持久化。 |
| `docs/prototype/` | 早期静态设计原型 [v0.2](docs/prototype/index.html) 与 [v0.4](docs/prototype/review.html)，仅保留设计演进记录。 |
| `frontend/demo/` | 早期 [Kotlin 离线实验查看器](frontend/demo/index.html)，对应 [analysis/profiles/limingjie.json](analysis/profiles/limingjie.json)，仅保留实验记录。 |

## 源码交付与许可

**源码交付必须使用 `git archive`**，从已复核且包含最新文档的提交生成干净归档。不要直接压缩工作目录。`HEAD` 不包含未提交的修改和新文件，归档前先确认所选提交包含 `docs/verification-evidence.md` 与 `LICENSE`。

```sh
git archive --format=zip --prefix=Impact-Trace-LLM/ --output=../Impact-Trace-LLM.zip HEAD
```

严禁打包 `data/local/`（含 SQLite 数据库、演示凭据及可能保存的模型 API Key）、`.env`、`tmp/`、`reports/generated/`、`.venv/`、`frontend/node_modules/`。归档只读取 Git 跟踪内容，交付前仍须确认这些路径未被跟踪。

本项目采用 [MIT LICENSE](LICENSE)，Copyright (c) 2026 Impact-Trace-LLM。分发时保留版权和许可文本。

## 文档索引

- **范围与进度**　[项目定位](docs/project-brief.md) · [项目现状](docs/project-status.md) · [需求规格](docs/requirements.md) · [路线图](docs/roadmap.md)
- **工作台设计**　[产品设计](docs/product-design.md) · [图形设计依据](docs/diagram-research.md) · [架构说明](docs/architecture.md)
- **开发与决策**　[实施方案](docs/implementation-plan.md) · [技术选型](docs/technology-evaluation.md) · [ADR](docs/adr/README.md) · [协作说明](CONTRIBUTING.md)
