"""审阅记录 CSV 导出：参数解析、字段过滤与 CSV 序列化。

边界约定：
- start/end 接受 ``YYYY-MM-DD`` 或 ISO 8601 时间串，闭区间；
- 起始时间晚于结束时间、时间格式错误、字段名未知均抛出 :class:`ExportError`；
- 空结果返回仅含表头的 CSV，由调用方通过响应头提示数量为 0。
"""

import csv
import io
from datetime import datetime, timedelta

FIELDS = (
    "id", "task_id", "author", "verdict", "test_status",
    "comment", "test_notes", "created_at",
)
MAX_PAGE_SIZE = 200


class ExportError(ValueError):
    def __init__(self, message: str, field: str):
        super().__init__(message)
        self.field = field


def _parse_moment(value: str, field: str) -> datetime:
    text = (value or "").strip()
    if not text:
        raise ExportError("请填写时间范围的起止时间。", field)
    try:
        if len(text) == 10:
            return datetime.strptime(text, "%Y-%m-%d")
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError as exc:
        raise ExportError("时间格式应为 YYYY-MM-DD 或 ISO 8601。", field) from exc


def time_range(start: str, end: str) -> tuple[int, int]:
    begin = _parse_moment(start, "start")
    finish = _parse_moment(end, "end")
    if len(end.strip()) == 10:
        finish += timedelta(days=1) - timedelta(seconds=1)
    if begin > finish:
        raise ExportError("起始时间不能晚于结束时间。", "start")
    return int(begin.timestamp()), int(finish.timestamp())


def select_fields(raw: str) -> list[str]:
    if not (raw or "").strip():
        return list(FIELDS)
    chosen = [part.strip() for part in raw.split(",") if part.strip()]
    unknown = [part for part in chosen if part not in FIELDS]
    if unknown:
        raise ExportError(f"未知字段：{', '.join(unknown)}；可选值：{', '.join(FIELDS)}。", "fields")
    if not chosen:
        raise ExportError("至少选择一个导出字段。", "fields")
    return list(dict.fromkeys(chosen))


def _moment_text(epoch: int) -> str:
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S")


def _safe_cell(value):
    """阻止 Excel 把 =、+、-、@ 开头的内容当作公式执行（CSV 注入）。"""
    text = "" if value is None else str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def render_csv(rows: list[dict], fields: list[str]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore", lineterminator="\r\n")
    writer.writeheader()
    for row in rows:
        record = dict(row)
        if "created_at" in record and isinstance(record["created_at"], int):
            record["created_at"] = _moment_text(record["created_at"])
        writer.writerow({key: _safe_cell(record.get(key, "")) for key in fields})
    return buffer.getvalue()
