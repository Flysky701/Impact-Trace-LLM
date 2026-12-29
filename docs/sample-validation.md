# 固定样例与人工核对

[验收证据总表](verification-evidence.md)采用 TinyDB 案例 B 的终版静态分析记录。本页给出源码依据和复查命令。样例分析只读 Git 对象，不导入 TinyDB 业务模块，不调用模型，也不运行目标测试。样例克隆与平台源码独立，使用含两个提交的完整历史，见[本机安装](local-development.md)。

## 案例 B · 更新和删除时跳过缺失的文档 ID

[父提交 8a2dc204](https://github.com/msiemens/tinydb/commit/8a2dc204c265c07ce8506a3599a28e720b6dcdd7) `8a2dc204c265c07ce8506a3599a28e720b6dcdd7`（`refactor: improve upsert docs, add operations type hints, test JSONStorage warning (#606)`）→ [目标提交 76d21d26](https://github.com/msiemens/tinydb/commit/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f) `76d21d26c682e1ca6ca25bd8e81edf9f609ac52f`（`fix: skip missing doc_ids in Table.update and Table.remove (#616)`，Fixes #591）。

Git 共 **3 文件，+95 / -20**。`tinydb/table.py` 为 +42 / -17，`tests/test_tinydb.py` 为 +47 / -0，`docs/changelog.rst` 为 +8 / -1。固定双提交分析默认聚焦前两个 Python 文件。站内 PR 按 Git 差异另列变更日志。

终版静态引擎在本机实测基准耗时：解析 Base **454.97 ms** + Head **425.02 ms**（合计 **879.99 ms**），拓扑构建 **394.26 ms**（12 个生产文件、2,603 行、125 个函数、15 个类、9 个测试文件），双版本影响分析 `analyze_change` **860.07 ms**（冷启动约 **1.27 s**），离线脱敏导出 JSON **34.75 ms**（97.6 KB）+ Markdown **37.05 ms**（75.1 KB，合计 **71.80 ms**，已验证无本机路径泄露）。下表行号来自 [head 的 table.py](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tinydb/table.py#L416-L654)。图的计数为节点数 / 边数，三项均为 `hasEdgeChanges=True`。

| 方法与范围 | base 行为 | head 行为 | flowGraph 的 base → head |
| --- | --- | --- | --- |
| `Table.update` L416–L490 | `doc_ids is not None` 时直接 `updated_ids = list(doc_ids)`，`updater` 逐项原地修改，遇缺失 ID 抛 `KeyError`，可能留下半更新状态。 | `requested_ids = list(doc_ids)`、`updated_ids = []`。在 `updater` 内先以 `doc_id in table` 过滤，再统一更新。 | 19 / 21 → 20 / 22 |
| `Table.upsert` L566–L606 | 用 `try ... except KeyError` 捕获更新失败。 | 删除已不可达的捕获块，直接 `updated_docs = self.update(document, cond, doc_ids)`，空列表走 `insert`。 | 13 / 16 → 11 / 13 |
| `Table.remove` L608–L654 | `doc_ids is not None` 分支逐项 `table.pop(doc_id)`，缺失时抛错。 | 先以 `doc_id in table` 过滤，再 `del table[doc_id]`。 | 13 / 14 → 14 / 15 |

`updater` 是嵌套函数。外层控制流图显示定义边界，过滤和修改顺序需要同时看函数体源码及补丁。节点数的增减不能单独证明缺失 ID 问题已修复。

### 哪条路径应该出现

- **召回真阳性**。`Table.upsert` 在 `tinydb/table.py:L598` 直接调用 `self.update(document, cond, doc_ids)`。反查调用者，`impactRadius` 只有 **Table.update → Table.upsert** 一条，`distance=1`、`alsoChanged=True`、`revision="head"`，锚点为 `tinydb/table.py:L566-L606`。反向 BFS 不再把全部变更根预置到 `visited`，调用者同时改动也会显示「自身也有改动」。
- **排除历史误报**。`Table.update_multiple` L514–L564 未调用 `Table.update`。L535 在内部 `perform_update` 中执行 `table[doc_id].update(fields)`，实际调用 `dict.update`。早期扁平 `ast.walk()` 错归外层并误配同名方法，终版 `_owned_nodes` 通过作用域剪枝消除了误报。
- **说明未解析边界**。[tinydb/database.py L251–L255](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tinydb/database.py#L251-L255) 的 `TinyDB.__getattr__` 把 `db.update(...)`、`db.remove(...)` 动态转发给默认 Table，静态图无法精确确定运行时接收者，不补造这条边。`parseErrorFiles=0`、`skippedFiles=[]`、`truncated=False`、`unresolvedCallCount=1344`，可展开前 50 条明细。总数来自两版，不能全部归因于该转发。

### 测试线索

`existingTests` 独立返回 **25 条**，全部 `status="not_run"`。其中 5 条 `source="changed_test"` 覆盖 [tests/test_tinydb.py](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tests/test_tinydb.py#L214-L306) 本次新增的全部回归测试。

| head 行号 | 测试 | 复核内容 |
| --- | --- | --- |
| L214 | `test_remove_ids_missing` | 删除时 ID 缺失 |
| L222 | `test_remove_ids_mixed` | 删除时有效和缺失 ID 混合 |
| L287 | `test_update_ids_missing` | 更新时 ID 缺失 |
| L296 | `test_update_ids_mixed` | 更新时有效和缺失 ID 混合 |
| L306 | `test_doc_id_missing_consistency` | 缺失 ID 处理的一致性 |

其余 **20 条** `source="static_call"` 分布在 `tests/test_tinydb.py`、`tests/test_tables.py`、`tests/test_storages.py`。它们是待复核的静态关联，不能据此声称测试已执行或通过。模型建议另列，不能覆盖已有测试。

### 在本机复查

完成依赖安装和 TinyDB 克隆后，从平台根目录打开 PowerShell。先确认父提交和 Git 统计，再进入 `backend/` 调用正式引擎。

```powershell
$base = '8a2dc204c265c07ce8506a3599a28e720b6dcdd7'
$head = '76d21d26c682e1ca6ca25bd8e81edf9f609ac52f'
git -C data/local/tinydb log -2 --format="%H %s" $head
git -C data/local/tinydb diff --no-ext-diff --no-textconv --numstat $base $head
Push-Location backend
@'
from collections import Counter
from pathlib import Path
import sys
from time import perf_counter
from app.repo_analyzer import analyze_change

repo = Path("../data/local/tinydb").resolve()
start = perf_counter()
r = analyze_change(repo, "TinyDB", sys.argv[1], sys.argv[2], use_llm=False)
print(round(perf_counter() - start, 2), r["baseSha"], r["headSha"])
for flow in r["flowComparisons"]:
    g = flow["flowGraph"]
    print(flow["symbolName"], [(len(g[s]["nodes"]), len(g[s]["edges"]))
          for s in ("base", "head")], g["hasEdgeChanges"])
print(r["impactRadius"])
print(Counter((t["source"], t["status"]) for t in r["existingTests"]))
print([t for t in r["existingTests"] if t["source"] == "changed_test"])
print({k: v for k, v in r["diagnostics"].items() if k != "unresolvedCalls"})
'@ | ..\.venv\Scripts\python.exe - $base $head
Pop-Location
```

上述毫秒级耗时为本机对 TinyDB 案例 B 的实测基准，不设为跨机器硬门槛。`scripts/inspect_sample.py` 是早期语法查询实验，复现上表使用 [repo_analyzer.py](../backend/app/repo_analyzer.py)。多跳和循环另由[小仓库用例](../backend/tests/test_analysis_engine.py)核对。

## 补充样例

- **TinyDB 案例 A**。`bd034d0e95d64a1da0e86387daa950eed3534fff` → [18d73a15066a04c77f19ae9a8c03d582bd344c0d](https://github.com/msiemens/tinydb/commit/18d73a15066a04c77f19ae9a8c03d582bd344c0d)，关闭缓存后拒绝读写。固定目标快照有 744 个可达提交，10 个库文件和 9 个测试文件通过当时的 AST 解析。`CachingMiddleware.write` 和 `close` 调用 `flush`，回归线索为 `tests/test_middlewares.py::test_caching_rejects_use_after_close`。这些统计只适用于该快照。
- **Kotlin / Room**。正式引擎的构建补丁、控制流和外键锚点见 `test_kotlin_build_and_room_anchors` 等测试。早期 [LimingjieDesktop 配置](../analysis/profiles/limingjie.json)及[离线查看器](../frontend/demo/index.html)保留独立实验记录，人工分组不作为 FR-23 自动活动图证据。
- **AI 修改**。两组 TinyDB 历史修复没有归因为 AI。[课程演示脚本](demo-scenario.md)使用独立归档中的 Codex 受控案例。
