# TinyDB 写入链 AI 首轮推断

提示词由本次实验执行过程拟定。仅依据 TinyDB 的表写入接口命名，解释 `Table.upsert`、`update`、`_update_table` 与 storage 的职责、调用链、数据结构及空结果行为，列出需要逐条查源码的推断。尚未把所选快照的实现提供给这一轮。

AI 初稿。带查询的 upsert 直观上可以先调用公开的 `search(cond)` 获取命中对象，随后交给 `update` 修改。空集合时走 `insert`。按表划分的存储常见做法是把当前表的文档映射交给 storage，由 storage 只持久化这一张表。预计链路为 `upsert → search/update → _update_table → Storage.write`，应在固定提交中核对实际的分支条件、读写粒度和共享数据缓存。
