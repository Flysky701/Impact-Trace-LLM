# 批量更新维护便签状态

`POST /api/projects/{project_id}/notes/batch-status` 将同一项目的一组已有便签设为已解决或重新打开。项目维护者和协作者可调用，写请求需带 `X-Requested-With: ImpactTrace` 和当前登录会话。

```json
{"note_ids": [2, 1, 2], "resolved": true}
```

每次提交 1–100 个正整数 ID。重复值按首次出现的顺序合并，`resolved` 接受 JSON 布尔值。一次事务只写当前项目范围内的便签。项目内不存在任一目标时回滚所有变更。

```json
{"note_ids": [2, 1], "resolved": true, "updated_count": 2}
```

响应计数表示本批确认并写入的不同目标数，重复执行同一请求的结果一致。查看者收到 403，目标缺失或属于其他项目时收到 404，请求字段不合规则时收到 422。单条更新接口仍可用。

从 `backend` 运行 `python -m pytest tests/test_note_batch_status.py`，可复现成功、重试、回滚、权限和参数验证。
