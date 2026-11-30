# 任务一 AI 辅助编程

项目为 [Impact-Trace-LLM](https://github.com/Flysky701/Impact-Trace-LLM)，基线为 `ab9b07e`。本任务使用 Codex 完成三轮代码草案与测试，以 Python 3.13.15、SQLite 3.50.4、FastAPI 0.142.2、SQLAlchemy 2.1.2、Pydantic 2.13.5、pytest 9.1.1、coverage.py 7.16.2 和 Git 2.55.0.windows.5 运行。正式提交材料应补写个人复核依据和实际 AI 使用占比。

## 结构化需求

| 项目 | 约定与验收 |
| --- | --- |
| 功能目标 | 项目维护者和协作者一次关闭或重开多条维护便签。复用已有 MaintenanceNote 和项目访问依赖。 |
| 输入 | 项目 ID、1–100 个 SQLite 可存的正整数便签 ID 和 JSON 布尔状态。验证空列表、超限、负数、字符串、布尔值冒充 ID 和溢出 ID。 |
| 输出 | 保持首次出现顺序的目标 ID、目标布尔值和去重后写入数。 |
| 边界与异常 | 查看者 403。首个不存在或跨项目的目标导致本批 404，已匹配目标回滚。重复 ID 合并，重复执行结果一致。 |
| 体量约束 | 每批最多 100 项，使用一条受项目范围限制的 UPDATE 和一次正常提交。无额外表或网络 I/O。 |
| 验收标准 | 关闭两条后重开一条，第三个项目状态保持原值。混入外项目和缺失 ID 时验证独立数据库会话无部分写入。批量测试覆盖失败路径和权限。 |

接口与复现入口见[批量更新维护便签状态](../../docs/batch-note-status.md)。

## 提示词与迭代

下表是本次实施的三轮约束，按顺序产生代码并运行相同测试。第一轮先建立可测试的基本路径，第二轮只增加原子性约束，第三轮只补重复 ID 语义。最终是否采纳由测试结果决定。

| 轮次 | 当轮提示词 | AI 实现差异 | 采纳与修正 |
| --- | --- | --- | --- |
| R1 | 复用便签和项目权限，实现限量批量状态接口。 | 逐条读取、验证、写入并提交，加入参数模型。 | 部分采纳。原子回滚两例失败，重复 ID 计数错误。资源与边界遗漏。 |
| R2 | 增加整批原子性，任一目标缺失时全部回滚。 | 一条带项目约束的 UPDATE RETURNING，匹配数不足执行回滚。 | 部分采纳。两例回滚通过，重复 ID 误报 404。边界遗漏。 |
| R3 | 仅补重复 ID，保留首次出现顺序并按唯一 ID 计数。 | SQL 前保序去重，保持同一事务。 | 采纳。原有接口代码保留，新增测试通过。 |

本轮可核查的程序输出为 [R1](round1-tests.txt)、[R2](round2-tests.txt) 和[最终测试](final-tests.txt)。本记录注明 AI 生成和工具核验，个人是否采纳及人工修改点可根据实际复查补记。

[R1 相对最终版本的代码差异](round1.diff)和 [R2 相对最终版本的代码差异](round2.diff)记录了两轮未采纳的写入与计数方式。

## TinyDB 源码理解

选择第三方 TinyDB 的表写入模块，源码固定在 [76d21d26](https://github.com/msiemens/tinydb/commit/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f)。[首轮 AI 推断](ai-understanding-first-pass.md)只依据接口命名，随后独立读取固定 Git 对象核对。

| 初始推断 | 固定源码结果 | 核对与偏差来源 |
| --- | --- | --- |
| upsert 先调用公开 search 检索，再 update | [table.py 的 upsert](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tinydb/table.py#L566)直接调用 update。查询条件在 update 内部 updater 使用。 | 不准确。根据接口名称推断出多一步公开查询。 |
| storage 只持久化当前表 | [table.py 的 _update_table](https://github.com/msiemens/tinydb/blob/76d21d26c682e1ca6ca25bd8e81edf9f609ac52f/tinydb/table.py#L787)读取所有表，替换当前表，再写入完整 tables。 | 不准确。把逻辑表边界当成存储读写粒度。 |
| update 无命中时 upsert 插入 | upsert 检查 update 返回的 ID 列表，空列表走 insert。未传条件且无 doc_id 时先抛 ValueError。 | 主路径准确，初稿漏掉前置条件。 |

[调用图](tinydb-write-flow.mmd)同时标明了更新、插入和前置错误分支。JSONStorage.write 序列化整棵表字典，执行 flush、fsync 和 truncate。

## 缺陷定位与回归

三个反例在隔离副本中构造。仅改一处代码，用对应测试复现，终版复测相同用例。以 D1 的受控假设为例，第一判断是接口响应的序列化将状态写反。实际用例先检查响应体，再开独立会话读 SQLite。响应断言通过，持久化断言失败，排除了该初始判断。检查 SQL 的赋值方向后修正根因。

| 缺陷 | 初步假设 | 定位结论与修改 | 复现证据 |
| --- | --- | --- | --- |
| D1 逻辑反转 | 响应字段序列化反向 | 错在 SQL 给 resolved 取反。持久化值使用请求中的实际布尔值。 | [D1 测试日志](D1-inverted-state.txt) |
| D2 事务资源 | 404 会撤销先前更改 | 提前 commit 释放了写事务，后续 404 无法撤回。匹配数不足应先 rollback。 | [D2 测试日志](D2-partial-commit.txt) |
| D3 边界 | SQL IN 会自动处理重复 ID | SQL 匹配唯一行，应用的比较分母仍含重复值。请求先保序去重。 | [D3 测试日志](D3-duplicate-ids.txt) |

## 重构与度量

在已安装后端依赖的环境中，从仓库根目录运行 `python evidence/task1/reproduce_defects.py tmp/defect-run`，脚本会创建三个隔离副本并各运行最小回归用例。然后从 backend 运行 `python -m pytest tests/test_note_batch_status.py` 验证终版。


`analyze_change` 原先在同一函数中准备快照、配对符号、生成流程差异、计算影响和生成报告。此次将流程对比代码整体提取为 `_flow_comparisons`，保持原有筛选、染色、顺序与输出字段。用 AST 统计函数有效行和圈复杂度估计值。复杂度按 if、循环、条件表达式、except、布尔短路及推导式计数，忽略 try 本身。空行与纯注释不计有效行，跨行语句按物理行计算。

具体数值、新增功能实测行覆盖率以及两组完整响应 SHA-256 见[度量 JSON](metrics.json)。同一 TinyDB 案例在直接比较和 PR 比较中的重构前后结果各自一致。重复片段数未单独测量，提取解决的是过长函数内多个职责交错。可读性可由提交人根据函数调用层次和参数归属独立给分。最终定向套件见[运行日志](final-tests.txt)。
