# 协作说明

先读[项目现状](docs/project-status.md)和[需求规格](docs/requirements.md)，从[验收证据总表](docs/verification-evidence.md)找到相关用例。通用开发、验证强度与人工审批遵循适用的 `AGENTS.md`。安装 Python 3.13、Node 22 与 Git 的步骤见[本机开发](docs/local-development.md)。

## 修改位置

- 正式后端在 `backend/app/`，测试在 `backend/tests/`。正式前端在 `frontend/src/`，单元和交互测试在 `frontend/tests/`，浏览器用例在 `frontend/e2e/`。
- `docs/prototype/` 保留设计演进，`frontend/demo/` 保留早期 Kotlin 离线实验。修改工作台请在正式源码中进行。
- 变更权限时核对账号角色和项目成员权限。变更图或报告字段时核对历史 JSON、版本、锚点、静态线索和导出。重要技术取舍记录到 [ADR](docs/adr/README.md)。

## 定向验证

从受影响的用例开始。以下示例分别在已安装依赖的 `backend/`、`frontend/` 和仓库根目录执行。

| 范围 | 示例 |
| --- | --- |
| 影响传播 | `python -m pytest tests/test_analysis_engine.py -k also_changed` |
| 审核冻结 | `python -m pytest tests/test_option_b_apis.py -k freeze` |
| 流程图 | `npm run test -- tests/FlowDiffCanvas.test.ts` |
| 文档 | 核对相对链接、术语与编号，运行 `git diff --check` 和 `git status --short`。 |

[CI](.github/workflows/ci.yml) 运行后端覆盖率、前端构建与单测覆盖率。[门禁脚本](scripts/check_coverage.py)要求两端行覆盖率分别 ≥75%，同时报告分支覆盖率。完整验收命令与自包含 Playwright 端到端测试（`npm run test:e2e`）见[测试方案](docs/testing-plan.md)。局部文档改动无需重复执行整套验收。

## 评审与交付

- 一次修改围绕一个主题，说明涉及的需求、代码位置、验证结果和确有影响的未验证项。提交主题可用 `docs:`、`feat:`、`fix:` 等前缀。
- 样例记录版本、输入、实际结果与缺口。区分自动化实测、历史记录、人工复核和独立实验。静态测试线索不得写成测试已通过。
- 外部模型调用遵守源码授权与费用范围。使用模拟响应验证失败分支，避免把真实密钥写进测试、截图或报告。
- 源码按[打包要求](README.md)使用 `git archive`，不提交本机配置、凭据、数据库、样例克隆或生成报告。保留 [MIT LICENSE](LICENSE) 和适用的第三方授权说明。
