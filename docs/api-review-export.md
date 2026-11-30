# 审阅记录导出接口

> 本文档由 AI 依据 `backend/app/export_service.py`、`backend/app/main.py` 生成初稿，人工核验范围为参数、返回值、错误分支与示例四项，共抽查 10 处（见报告表 14）。

## GET /api/projects/{project_id}/reviews/export

按时间范围导出项目的审阅记录，返回可直接用 Excel 打开的 CSV 文件。

### 路径参数

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| project_id | integer | 项目 ID；调用者须为项目成员或管理员，否则返回 404 |

### 查询参数

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| start | string | 是 | — | 起始时间，`YYYY-MM-DD` 或 ISO 8601，闭区间 |
| end | string | 是 | — | 结束时间；仅写日期时包含当天 23:59:59 |
| fields | string | 否 | 全部字段 | 逗号分隔的字段名，可选 `id,task_id,author,verdict,test_status,comment,test_notes,created_at` |
| page | integer | 否 | 1 | 页码，取值 1～100000 |
| page_size | integer | 否 | 50 | 每页条数，取值 1～200 |

### 响应

- 状态码 `200`，`Content-Type: text/csv; charset=utf-8`，正文带 UTF-8 BOM，便于 Excel 识别中文。
- 响应头 `X-Total-Count` 为时间范围内的总条数，`X-Result-Count` 为本次返回条数。
- 结果为空时仍返回 200，正文只有表头，`X-Result-Count` 为 `0`。

### 错误

| 状态码 | 场景 | 提示示例 |
| --- | --- | --- |
| 422 | 时间格式无法解析 | `参数 start 无效：时间格式应为 YYYY-MM-DD 或 ISO 8601。` |
| 422 | 起始时间晚于结束时间 | `参数 start 无效：起始时间不能晚于结束时间。` |
| 422 | 字段名不在白名单 | `参数 fields 无效：未知字段：secret；可选值：...` |
| 422 | page 或 page_size 越界 | 由 FastAPI 参数校验返回 |
| 404 | 非项目成员 | `项目不存在或无权访问。` |

### 调用示例

```bash
curl -H "Cookie: impact_session=<token>" \
  "http://127.0.0.1:8765/api/projects/3/reviews/export?start=2026-05-01&end=2026-05-31&fields=id,verdict,comment&page=1&page_size=50" \
  -o reviews.csv
```

### 边界与限制

- 单页最多 200 行，总数通过 `X-Total-Count` 获取，超出部分需翻页。
- CSV 使用 `\r\n` 换行；字段中的逗号、双引号与换行由 `csv` 模块转义。
- `created_at` 输出为本地时区的 `YYYY-MM-DD HH:MM:SS`。
