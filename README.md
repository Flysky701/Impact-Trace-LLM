# Impact-Trace-LLM

**基于 LLM 与代码知识图谱的软件变更影响平台**

项目源于课程作业，关注阅读项目时难以理解整体架构、难以判断 AI 修改代码的影响这两个问题。目标是结合代码知识图谱与大语言模型，帮助使用者理解项目结构、回顾 AI 修改过程，并获得有源码依据的变更解释。

计划由 1 人在一个月以内完成可演示、功能基本可用的 Web 原型，具体工期可浮动。首版范围已确定为“项目结构浏览 → 记录修改任务 → 对比修改前后 → 解释潜在影响 → 审核与测试记录”。采用开发者和审核者／测试负责人两个角色，按 10 个核心功能组织，前后端自有业务源码行覆盖率分别须达到 ≥75%。首版分析 Python，以具有完整 Git 历史的 TinyDB 为主样例；多语言作为扩展方向。

ImpactTrace 部署在服务器上，开发者和审核者通过浏览器访问同一个工作台。服务器连接公司 Git 仓库，保存 Pull Request、架构影响和审核记录。系统管理员分配工作副本、开发者和审核者，并管理全站 AI。

## 环境要求

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.13 | 后端与代码解析；依赖锁定在 `backend/requirements.lock` |
| Node.js | 24 | 前端构建；依赖锁定在 `frontend/package-lock.json` |
| Git | 2.29+ | 读取被分析仓库的 Git 对象；同步分支使用 `--refmap` 与 `--no-write-fetch-head` |
| Docker + Compose V2（可选） | — | 服务器模式部署 |

Kotlin 离线分析需要额外安装 `backend/requirements-analysis.txt` 中的 tree-sitter 依赖；未安装时 Python 项目与其余功能不受影响，分析 Kotlin 仓库会返回 `422` 并提示安装。

## 快速开始

```bash
# 1. 后端依赖（Windows 将 .venv/bin 换成 .venv\Scripts）
python -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.lock -r backend/requirements-analysis.txt

# 2. 构建前端
cd frontend && npm ci && npm run build && cd ..

# 3. 初始化演示账号并启动（Windows 可在仓库根目录运行 .\scripts\start-local.ps1）
cd backend
../.venv/bin/python -m app.bootstrap && \
  ../.venv/bin/python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8765
```

打开 <http://127.0.0.1:8765>，用初始化时创建的演示账号 `developer` / `12345678` 登录。仓库接入步骤见[本机启动与开发](docs/local-development.md#接入-tinydb)。

## Docker 部署

在项目根目录的 `.env` 中设置团队实际访问的地址，例如 `IMPACT_PUBLIC_URL=http://review.intra.example:8765`。在服务器上运行：

```sh
docker compose up -d --build
```

第一次部署需要创建账号、接入仓库。开发人员之后可以照常向公司 Git 推送分支，在工作台同步后发起审阅。[服务器部署与首次使用](docs/server-deployment.md)

2026-11-06 产品方向调整为 **Git 代码审阅工作台**：以修改前后流程对照、旧图改动标红、分层架构图和源码依据为核心；测试与覆盖率作为审阅证据，问答作为上下文辅助。保留首版 10 项功能，按有限 Python 范围先打通真实流程。详见[产品设计 v0.3](docs/product-design.md)、[功能优先级](docs/roadmap.md)与[源码现状](docs/project-status.md)。

## 当前可运行版本

开发者在「提交代码」中新建功能分支、暂存文件并提交，然后点击「发起 Pull Request」并确认合入目标。项目指定的审核者登录后，在「Pull Requests」打开请求，查看文件差异和架构影响，点击「在整体架构中查看」定位相关模块，再提交审阅结论。PR 固定两个版本，审核结果保存在本机。模型设置和管理员初始化见[本机使用说明](docs/local-development.md#设置全站-ai-模型)。

新增 **LimingjieDesktop 离线图谱 Demo**：从本机 Git 和工作区自动提取 Kotlin 模块依赖、函数活动、变更标记与 Room 数据库图，并提供源码定位和改进线索。场景层为有证据的人工分组，调用目标仍是静态候选；没有接入 DeepSeek 或执行目标项目。运行方式见[离线代码图谱 Demo](docs/local-development.md#离线代码图谱-demo)。产物保存在被 Git 忽略的 `reports/generated/`，不与公开源码一起提交。

独立的[仓库审阅原型 v0.4](docs/prototype/review.html)展示“代码 / 架构 / 比较 / 检查 / 审阅记录”，包含前后流程、旧图标红、真实 diff，以及新增的“活动图”：从整体场景展开模块活动，再定位函数与代码。架构页提供模块依赖、调用关系与 TinyDB 逻辑数据模型。使用固定提交，活动与流程为人工整理，问答为人工示例，覆盖率未导入，审核刷新重置；不代表正式后端已具备自动生成能力。

[旧版原型 v0.2](docs/prototype/index.html)保留用于查看早期“项目概览 → 新建分析 → 报告 → 审核 → 历史”的页面安排。两版均不连接模型。

2026-10-04 更新至产品原型 v0.2：以整体代码关系图为主要视图，在图中标注改动及影响候选；配合结构树和影响清单查看完整范围。关系数据来自 TinyDB 固定快照的静态提取，仍不是正式分析引擎。

- 服务器模式由管理员分配项目，开发者与审核者登录即可看到分配给自己的仓库。
- 从服务器上的工作副本浏览提交和固定版本源码。开发者可从已配置的 `origin` 同步分支。
- 已以 TinyDB 完成浏览器中的开发者接入、源码读取、审核者查看及手机窄屏检查。
- 2026-10-02 的测试记录：后端 15 项、前端 17 项、浏览器流程 1 项通过；当时已实现代码的行覆盖率后端 99.06%、前端 99.02%。这些指标不代表尚未实现的分析模块，本次现状整理未重新运行测试。

Windows 本机开发与演示可运行 `./scripts/start-local.ps1`，访问 <http://127.0.0.1:8765>。演示账号见[本机启动与开发](docs/local-development.md)。

GitHub 公开仓库：[Flysky701/Impact-Trace-LLM](https://github.com/Flysky701/Impact-Trace-LLM)。默认分支：`main`。

## 预期使用流程

1. 接入代码仓库，浏览模块、文件和主要依赖，查看附源码依据的结构说明。
2. 记录一次 AI 修改任务的用户要求与修改前后提交；已有对话或操作记录可人工附加。
3. 解析差异，定位变更实体，生成潜在影响集合和传播路径。
4. 由 LLM 基于代码片段与关系证据解释实际改动、可能影响和需复核的问题。
5. 在报告中查看任务要求、实际改动、源码定位及建议检查项。
6. 审核者确认风险、添加意见、手动记录测试结果；两类角色均可查看历史分析和审核记录。

## 项目文档

| 文档 | 内容 |
| --- | --- |
| [文档索引](docs/README.md) | 按读者整理的全部文档与阅读路线 |
| [接口文档](docs/api.md) | 鉴权、权限模型、核心端点、错误码与调用示例 |
| [变更记录](CHANGELOG.md) | 按版本记录新增、变更与移除 |
| [项目现状](docs/project-status.md) | 按正式实现、实验、原型区分 F1～F10 的完成情况与缺口 |
| [项目定位](docs/project-brief.md) | 背景、目标、范围与待澄清问题 |
| [本机启动与开发](docs/local-development.md) | 依赖安装、账号初始化、启动和测试命令 |
| [首版实施方案](docs/implementation-plan.md) | 技术栈、页面流程、模块与单人实施顺序 |
| [样例验证](docs/sample-validation.md) | TinyDB 固定提交、真实历史案例及实验结果 |
| [测试方案](docs/testing-plan.md) | 前后端覆盖率口径、关键测试与演示验收 |
| [需求规格 v0.2](docs/requirements.md) | 核心范围、流程图差异、分层架构、指标与问答边界 |
| [产品设计 v0.3](docs/product-design.md) | Git 仓库式页面、前后流程对照、视觉层级与实施边界 |
| [仓库审阅原型](docs/prototype/review.html) | 独立的固定案例演示；不代表自动分析或模型功能已实现 |
| [架构图设计参考](docs/diagram-research.md) | GitHub skills、LikeC4、DeepWiki 等来源与采用方式 |
| [课程演示脚本](docs/demo-scenario.md) | 8～10 分钟主线、真实 AI 补充案例与验证材料清单 |
| [概念架构](docs/architecture.md) | 逻辑模块、数据流与图谱建模草案 |
| [技术选型计划](docs/technology-evaluation.md) | 评估维度、验证实验与决策方式 |
| [阶段计划](docs/roadmap.md) | 首版里程碑、功能扩展优先级、启动条件与验收结果 |
| [架构决策记录](docs/adr/README.md) | 保存后续技术决策及理由 |
| [协作说明](CONTRIBUTING.md) | 本地起步和提交约定 |

## 当前进度

- [x] 建立项目文档与基础文件配置。
- [x] 初始化本地 Git 仓库并建立 GitHub 公开仓库。
- [x] 明确课程项目定位、主要使用诉求和一个月以内的交付约束。
- [x] 确认课程功能、角色与测试覆盖要求，以及双角色和基础结构浏览、AI 修改记录的首版范围。
- [x] 确定 TinyDB 主样例和 Python 首批语言，核对完整历史与两个修复案例。
- [x] 形成技术实施基线、前后端覆盖率方案和单人阶段计划。
- [x] 建立前后端应用骨架、锁定依赖并完成登录、项目权限、Git 历史与源码界面。
- [x] 完成当前模块的自动化测试、覆盖率和真实浏览器流程验证。
- [ ] 确认模型实际接入、可用模型与资源预算。
- [ ] 评审并确定首版需求。
- [x] 形成需求规格 v0.1、可点击产品原型和课程演示脚本，供体验评审。
- [x] 完成 AST 与基础图查询实验；详细结果和边界已记录。
- [ ] 完成正式符号解析、影响图及真实 LLM 接入验证。
- [ ] 实现从代码变更到影响报告的完整流程。

课程约束与首版范围已确认，技术方案已作为实施基线记录；具体依赖版本和标注为待验证的能力仍需实验，不能视为已实现。

## 本地开发

安装细节、账号初始化、测试与覆盖率命令见[本机启动与开发](docs/local-development.md)；样例复现步骤见[样例验证](docs/sample-validation.md)；后续里程碑见[阶段计划](docs/roadmap.md)。

在其他目录或机器获取项目：

```sh
git clone https://github.com/Flysky701/Impact-Trace-LLM.git
cd Impact-Trace-LLM
```

## 配置项

全部配置通过环境变量或根目录 `.env` 提供，可从 [.env.example](.env.example) 复制。页面中保存的模型配置优先于环境变量。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `IMPACT_MODE` | `local` | `local` 本机演示、`server` 团队部署；决定账号创建方式、仓库分配与 `/api/dev/*` 是否可用 |
| `IMPACT_REPOSITORY_ROOTS` | local 为 `data/local/`，server 为 `data/server/repositories/` | 允许接入的仓库目录。多个目录用系统分隔符：Windows 为 `;`，Linux/macOS 为 `:` |
| `IMPACT_DATABASE_URL` | `sqlite:///data/<mode>/impacttrace.db` | 数据库连接串，默认 SQLite 文件 |
| `IMPACT_PUBLIC_URL` | 空 | server 模式必填，浏览器实际访问的地址，用于 Host 与 Origin 校验 |
| `IMPACT_SECURE_COOKIES` | 自动 | `1` 强制会话 Cookie 带 `Secure`；HTTPS 部署时默认开启 |
| `IMPACT_LLM_PROVIDER` | `openai_compatible` | 协议：`openai_compatible` / `gemini` / `anthropic` |
| `IMPACT_LLM_BASE_URL` | `https://api.deepseek.com/v1` | 模型服务地址 |
| `IMPACT_LLM_API_KEY` | 空 | 密钥；也可由管理员在「AI 模型设置」中填写 |
| `IMPACT_LLM_MODEL` | `deepseek-chat` | 模型名称 |
| `IMPACT_OPENAI_PROXY` | 空 | 仅当调用 OpenAI 官方接口时使用的 HTTP 代理 |
| `IMPACT_PORT`、`IMPACT_BIND_ADDRESS` | `8765`、`0.0.0.0` | 仅供 `compose.yaml` 发布端口使用 |

## 常见问题

**启动时报 `Python environment is missing` 或 `Frontend build is missing`。**
`scripts/start-local.ps1` 要求 `.venv` 位于仓库根目录，且 `frontend/dist/index.html` 已生成。先完成「快速开始」的第 1、2 步。

**登录后看不到任何项目，或接入仓库提示路径不在允许目录。**
项目需要在界面中「接入仓库」，路径必须位于 `IMPACT_REPOSITORY_ROOTS` 之内。Windows 上多个目录用 `;` 分隔，Linux/macOS 用 `:`。

**右上角一直显示「AI 模型 · 未配置」。**
local 模式下 `developer` 也可点击该按钮自行配置；server 模式只有系统管理员可以设置全站模型。未配置时静态分析与审阅仍可正常使用，只是没有 AI 解读。

**用 curl 调接口返回 403「请求缺少同源操作标识」。**
所有写请求必须带 `X-Requested-With: ImpactTrace`。如果请求带 `Origin`，其值必须与本站地址一致。详见[接口文档](docs/api.md)。

**发起分析后请求很久不返回。**
分析在请求内同步执行，大仓库或启用 AI 解读时耗时较长。可先关闭 `use_llm` 只跑静态分析，或调大反向代理的超时时间。

## 许可证

许可证尚未确定；公开发布或分发前应补充相应授权说明。
