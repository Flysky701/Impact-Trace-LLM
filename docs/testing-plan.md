# Option B 测试与覆盖率

[验收证据总表](verification-evidence.md)把功能、用例、源码与验收记录对应起来。本页说明平台覆盖率如何生成和判定。局部开发按影响选择用例，文档修改只检查引用、内容和变更范围。

## 自动化验收基线

下表为终版主仓全量实测基线。两端的覆盖分母为平台自有业务源码。目标仓库、静态测试线索、审核者填写的结果和 Playwright 流程均不进入这两组单测统计。

| 平台范围与工作目录 | 实测命令 | 通过数 | 行覆盖率 | 分支覆盖率 |
| --- | --- | --- | --- | --- |
| `backend/` 的 `app/` | `pytest --cov=app --cov-branch` | 211 passed | **94.75%**（3,949 / 4,168） | **87.54%**（1,553 / 1,774） |
| `frontend/` 的 `src/**/*.{ts,vue}` | `npm run build` 后执行 `npm run test:coverage` | 101 passed，8 个测试文件 | **91.27%**（2,017 / 2,210） | **82.05%**（2,614 / 3,186） |

- [后端配置](../backend/pyproject.toml)指定源目录 `app` 并开启 `branch = true`。行覆盖率取 Cobertura 的 `lines-covered / lines-valid`，分支取 `branches-covered / branches-valid`。不要用 pytest-cov 的行与分支混合总数替代行指标。
- [前端配置](../frontend/vite.config.ts)用 jsdom、Vitest 与 V8，显式包含 `src/**/*.{ts,vue}`。用 `coverage-summary.json` 的 `total.lines`、`total.branches` 计数独立计算。构建包含 `vue-tsc --noEmit` 和 Vite 打包。
- [门禁脚本](../scripts/check_coverage.py)仅依赖 Python 标准库，跨平台读取两份报告。**后端和前端行覆盖率各自 ≥75%**，不能相互抵消。分支覆盖率默认报告，可另设 `--min-branch-coverage`。未达门槛返回 1，报告缺失或格式无效时报错。

## 复现命令

按[本机开发](local-development.md)安装依赖后，在根目录使用已激活的 Python 3.13 环境和 Node 22。下列命令比实测简写增加 XML 输出，以便门禁读取。

```sh
cd backend
python -m pytest --cov=app --cov-branch --cov-report=term-missing --cov-report=xml:coverage.xml
cd ../frontend
npm ci
npm run build
npm run test:coverage
cd ..
python scripts/check_coverage.py --min-line-coverage 75
```

[CI 工作流](../.github/workflows/ci.yml)响应 push、pull_request 和手动触发。后端安装 `requirements.lock` 与 `requirements-analysis.txt`，由配置开启分支统计并写出 `backend/coverage.xml`。前端安装锁定依赖，构建并生成 `frontend/coverage/coverage-summary.json`。两个作业在各自目录分别执行 `python ../scripts/check_coverage.py --only backend --min-line-coverage 75` 和 `--only frontend` 对应命令。若 Vitest 已写报告但门槛失败，前端作业仍可打印门禁结果。

## 定向验证矩阵

| 变更范围 | 首选验证入口 | 要核对的行为 |
| --- | --- | --- |
| 权限与持久化 | [test_option_b_apis.py](../backend/tests/test_option_b_apis.py)、[test_server_mode.py](../backend/tests/test_server_mode.py) | 旧 SQLite 补列、密码重置撤销会话、项目权限、403/404、Host 与同源检查 |
| Git 与版本 | [test_git_service.py](../backend/tests/test_git_service.py)、[test_pull_requests.py](../backend/tests/test_pull_requests.py) | 同仓库写锁、禁外部差异与本地钩子、PR 三个 SHA、旧图和补丁同基准 |
| 双语言分析 | [test_analysis_engine.py](../backend/tests/test_analysis_engine.py)、[test_code_graph.py](../backend/tests/test_code_graph.py) | 装饰器、嵌套边界、Gradle、Room、控制流、跨版本隔离、循环、3 层与 25 项截断、超 2 MiB 文件 |
| 模型与问答 | [test_workbench.py](../backend/tests/test_workbench.py)、[test_chat_sessions.py](../backend/tests/test_chat_sessions.py)、引擎及接口用例 | 模拟多协议、锚点过滤、异常降级、同提交历史过滤、已有测试保留。模拟结果不证明真实账号可用。 |
| 目标仓库检查 | [test_coverage_service.py](../backend/tests/test_coverage_service.py)、[ChecksView.test.ts](../frontend/tests/ChecksView.test.ts) | 五类输入、拒绝 XML 声明中的 DOCTYPE / ENTITY、五态、分母及 head 未覆盖行回源 |
| 审核与导出 | [ReviewView.test.ts](../frontend/tests/ReviewView.test.ts)、[test_export_service.py](../backend/tests/test_export_service.py)、接口用例 | `passed`、`failed`、`blocked`、`not_run` 均需非空说明，空白 422。并发审核后原地解释 409，重试关联、导出脱敏、读取零模型调用。 |
| 图和源码 | [FlowDiffCanvas.test.ts](../frontend/tests/FlowDiffCanvas.test.ts)、[TopologyCanvasAndAdmin.test.ts](../frontend/tests/TopologyCanvasAndAdmin.test.ts)、[CodeExplorerPreview.test.ts](../frontend/tests/CodeExplorerPreview.test.ts) | 配对高亮、三模式、键盘定位、语义边与文件预览 |
| 门禁本身 | [test_check_coverage.py](../backend/tests/test_check_coverage.py) | 两端独立阈值、分支报告、无效输入及退出状态 |

## 浏览器验收

端到端浏览器验收通过 `frontend/` 下的 `npm run test:e2e`（对应 [Playwright 配置](../frontend/playwright.config.ts) 与 [workspace.spec.ts](../frontend/e2e/workspace.spec.ts)）运行，先确保已执行 `npm run build` 生成 `frontend/dist`。

Playwright 已重构为完全自包含流程：在独立端口（默认 `18765`，避免与本机 `8765` 冲突）自动拉起隔离的 FastAPI 后端、使用临时 SQLite 数据库和临时多文件 Python Git 仓库，零依赖本机共享 `data/local/` 或演示凭据文件。测试覆盖：

- 开发者登录、接入仓库并分配审核者、架构拓扑 L1/L2/L3 下钻与数据模型视图；
- 固定 SHA 代码浏览、源码行高亮及文件预览；
- 固定双提交对比（`commit_compare`）验证影响清单与 `alsoChanged`「自身也有改动」徽章；
- 「前后流程图 Diff」中 `FlowDiffCanvas` 的前后对照 / 旧图标红 / 原始旧图三模式与点击跳源码；
- 「检查与覆盖率」导入真实 Cobertura XML 覆盖率报告、核对变更行覆盖率与未覆盖行跳转、校验已有测试线索与模型建议分区；
- Markdown / JSON 脱敏导出、`ai_change` 原始操作日志与缺失阶段录入，以及开发者审核区只读；
- 切换审核者账号验证禁止分析与导入覆盖率、提交含必填未执行原因的 `not_run` 审核记录（标注「手动记录，平台未执行」）、刷新重开确认已审核任务冻结原地 AI 解读且零 `pageerror`；
- `390×844` 窄屏响应式无横向溢出校验。

端到端流程独立于 Vitest 单测统计和无头单元 CI 作业；课程现场的手工复核顺序另见[演示脚本](demo-scenario.md)。

## 目标仓库报告的独立验收

向 `POST /api/projects/{project_id}/coverage` 提交可解析的 Git 版本、来源、范围、采集时间和报告文本。`format=auto` 可识别 XML 或 JSON。支持 Cobertura XML、JaCoCo XML、coverage.py JSON、Vitest/Istanbul `coverage-final.json` 及自定义 JSON。自定义格式可用下列最小示例检查解析，文件与行号为演示数据。

```json
{"files":{"src/example.py":{"covered":[2,3],"missed":[5]}}}
```

`GET /api/projects/{project_id}/analyses/{task_id}/checks` 按 head 选择最新匹配报告。核对 `not_imported`、`revision_mismatch`、`not_applicable`、`partial`、`matched`。变更可执行行由 head 增改行与覆盖报告中已覆盖或漏测行求交，结果为 0..100 百分数。没有分母时保留空值。平台不运行目标测试，人工状态在页面和导出中标注「手动记录，平台未执行」。
