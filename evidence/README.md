# 过程证据清单

所有日志均由本人本机实际执行产生，未修改内容。环境：Windows 11、Python 3.12.7、Node v24.14.0、npm 11.9.0、Git 2.56.1。

| 编号 | 文件 | 对应任务 | 说明 |
| --- | --- | --- | --- |
| E1 | `E1-build-first.log` | 任务二 | 首次执行 `scripts/build.ps1` 的四阶段耗时与产物 |
| E1 | `E1-build-second.log` | 任务二 | 第二次（增量）执行同一脚本的结果 |
| E2 | `E2-pytest-backend.log` | 任务一 | 后端 61 项用例与 `--cov=app` 输出，总覆盖率 91.80% |
| E2 | `E2-coverage-backend.xml` | 任务一 | Cobertura 格式覆盖率原始数据（可导入 IDE 复核） |
| E2 | `E2-vitest-frontend.log` | 任务一 | 前端 39 项用例与 v8 覆盖率（行 87%） |
| E3 | `E3-dependency-tree.txt` | 任务二 | `pipdeptree` 完整依赖树 |
| E3 | `E3-pip-audit.json` | 任务二 | `pip-audit -r backend/requirements.lock` 结果（4 条告警 / 2 个包） |
| E3 | `E3-npm-audit.json` | 任务二 | `npm audit --json` 结果（9 条告警：1 high、8 moderate） |
| E4 | `E4-loc-report.txt` | 实验准备 | 自写统计脚本输出：77 个源文件、16 611 行有效代码 |
| E5 | `E5-radon-before.txt` / `E5-radon-after.txt` / `E5-mi-after.txt` | 任务一 | 重构前后圈复杂度与可维护性指数 |
| E5 | `E5-call-graph.mmd` | 任务一 | 模块调用图（Mermaid 源码） |
| E6 | `E6-review-notes.md` | 任务四 | 代码审查意见记录与自动化审查对比 |

未生成或待补的证据：

- 依赖自动更新 PR 截图：`.github/dependabot.yml` 已提交，但 GitHub 需在默认分支上按周调度，报告完成时尚未产生首个自动 PR。
- 浏览器流程截图：未运行 Playwright 端到端用例。
