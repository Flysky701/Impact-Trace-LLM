"""Offline, redacted JSON and Markdown exports of an existing analysis."""

import re
from datetime import datetime, timezone


_TASK_TYPES = {"pull_request": "合并请求", "commit_compare": "版本对比", "ai_change": "AI 任务记录"}
_STATUSES = {"completed": "已完成", "partial": "部分完成", "failed": "分析失败"}
_LLM_STATUSES = {
    "not_requested": "未请求", "not_configured": "未配置", "generated": "已生成", "failed": "生成失败",
}
_VERDICTS = {"approved": "通过", "attention": "需关注", "needs_work": "需修改"}
_TEST_STATUSES = {"not_run": "未执行", "passed": "测试通过", "failed": "未通过", "blocked": "受阻"}
_MANUAL = "手动记录，平台未执行"
_SECRET = "[REDACTED_SECRET]"
_PATH = "[REDACTED_PATH]"
_TOKEN = re.compile(r"(?i)(?<![a-z0-9])(?:sk-|AIza|ghp_|github_pat_)[a-z0-9_.-]+")
_BEARER = re.compile(r"(?i)(?<![a-z0-9])Bearer[ \t]+[a-z0-9._~+/=-]+")
_KEY_VALUE = re.compile(
    r"""(?i)((?<![a-z0-9])api[_-]?key["']?[ \t]*[:=][ \t]*)(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;'"&<>，。；]+)"""
)
_BOUNDARY = r"(?<![a-z0-9_./\\])"
_PATH_START = rf"(?:(?<![a-z0-9])[a-z]:[\\/]+|\\\\|{_BOUNDARY}/(?!/))"
_PATH_CHAR = r"""[^\s<>"'|,;(){}\[\]\x60，。；、（）【】]"""
_ABSOLUTE = re.compile(
    rf"""(?P<url>https?://{_PATH_CHAR}+)"""
    rf"""|(?P<quote>["']){_PATH_START}[^\r\n"']+(?P=quote)"""
    rf"""|{_PATH_START}{_PATH_CHAR}+""", re.I,
)


def redact_text(text: str, extra_paths: tuple[str, ...] = ()) -> str:
    """Mask repository roots (including mixed separators), local paths and credentials."""
    for path in extra_paths:
        if not path or not path.rstrip("\\/"):
            continue
        parts = re.split(r"[\\/]+", path.rstrip("\\/"))
        prefix = r"[\\/]+".join(map(re.escape, parts))
        pattern = _BOUNDARY + prefix + rf"(?![a-z0-9_.-])(?:[\\/]+{_PATH_CHAR}*)?"
        text = re.sub(pattern, _PATH, text, flags=re.I)
    text = _BEARER.sub("Bearer " + _SECRET, text)
    text = _KEY_VALUE.sub(lambda m: m[1] + _SECRET, text)
    text = _TOKEN.sub(_SECRET, text)

    def replace_path(match):
        if match["url"]:
            return match["url"]
        quote = match["quote"] or ""
        return quote + _PATH + quote

    return _ABSOLUTE.sub(replace_path, text)


def _redact(value, paths):
    if isinstance(value, str):
        return redact_text(value, paths)
    if isinstance(value, (list, tuple)):
        return [_redact(item, paths) for item in value]
    if isinstance(value, dict):
        clean = {}
        for key, item in value.items():
            if key in ("repository_path", "repositoryPath"):
                continue
            name = redact_text(str(key), paths)
            if name.lower() in ("api_key", "api-key", "apikey"):
                clean[name] = _SECRET
            else:
                clean[name] = _redact(item, paths)
        return clean
    return value


def _raw_log(task, result):
    content = task.get("raw_log") or ""
    provided = bool(content.strip())
    meta = result.get("rawLogMeta") or {}
    source = task.get("raw_log_source") or meta.get("source")
    stages = task.get("missing_stages", meta.get("missingStages"))
    return {
        "provided": provided,
        "content": content if provided else "",
        "source": (source or "人工附加（未声明来源）") if provided else "未提供",
        "missingStages": stages or ([] if provided else ["原始操作过程记录"]),
        "note": "仅收录人工提供的原始记录。模型事后解释不能作为原始过程记录。",
    }


def _task(task, result):
    kind = task.get("task_type", "")
    status = task.get("status") or result.get("status", "")
    llm = task.get("llm_status") or result.get("llmStatus", "not_requested")
    return {
        "id": task.get("id"), "taskType": kind, "taskTypeLabel": _TASK_TYPES.get(kind, kind),
        "title": task.get("title", ""), "userPrompt": task.get("user_prompt", ""),
        "createdAt": task.get("created_at"), "rawLog": _raw_log(task, result),
        "baseRef": task.get("base_ref", ""), "headRef": task.get("head_ref", ""),
        "baseSha": task.get("base_sha") or result.get("baseSha", ""),
        "headSha": task.get("head_sha") or result.get("headSha", ""),
        "baseTipSha": task.get("base_tip_sha") or result.get("baseTipSha"),
        "status": status, "statusLabel": _STATUSES.get(status, status),
        "llmStatus": llm, "llmStatusLabel": _LLM_STATUSES.get(llm, llm),
    }


def _review(review):
    verdict = review.get("verdict", "")
    test = review.get("test_status", "not_run")
    return {
        "id": review.get("id"), "authorUsername": review.get("author_username", ""),
        "createdAt": review.get("created_at"), "verdict": verdict,
        "verdictLabel": _VERDICTS.get(verdict, verdict), "comment": review.get("comment", ""),
        "testStatus": test, "testStatusLabel": _TEST_STATUSES.get(test, test),
        "testNotes": review.get("test_notes", ""), "testStatusNote": _MANUAL,
    }


def _anchor(anchor, default_revision):
    return {"revision": default_revision, **anchor}


def _flow(flow):
    entry = {key: flow.get(key) for key in ("id", "plainTitle", "symbolName", "moduleId", "status", "path")}
    for side, revision in (("beforeSteps", "base"), ("afterSteps", "head")):
        entry[side] = [
            {**step, "anchors": [_anchor(a, revision) for a in step.get("anchors", [])]}
            for step in flow.get(side, [])
        ]
    if flow.get("flowGraph") is not None:
        entry["flowGraph"] = flow["flowGraph"]
    return entry


def _impact(item):
    keys = ("id", "plainName", "symbolName", "moduleId", "distance", "alsoChanged", "chain", "reason")
    return {**{key: item.get(key) for key in keys},
            "anchor": _anchor(item["anchor"], "head") if item.get("anchor") else None}


def _diagnostics(task, result, checks):
    raw = {**(task.get("diagnostics") or {}), **(result.get("diagnostics") or {}),
           **(checks.get("diagnostics") or {})}
    defaults = {
        "changedFileCount": len(result.get("fileChanges", [])),
        "changedFlowCount": len(result.get("flowComparisons", [])),
        "impactCount": len(result.get("impactRadius", [])),
        "parseErrorFiles": len(raw.get("parseErrorFilePaths") or []),
        "parseErrorFilePaths": [], "skippedFiles": [],
        "unresolvedCallCount": len(raw.get("unresolvedCalls") or []),
        "unresolvedCalls": [], "truncated": False, "truncationReason": "",
    }
    return {key: raw.get(key, default) for key, default in defaults.items()}


def _explanation(summary, result):
    risks = [{**risk, "anchors": [_anchor(a, "head") for a in risk.get("anchors", [])]}
             for risk in summary.get("riskPoints", [])]
    keys = ("mode", "model", "headline", "beforeVsAfter", "llmError", "promptVersion", "latencyMs", "usage")
    return {**{key: summary.get(key, result.get(key)) for key in keys}, "riskPoints": risks}


def export_task_json(project_meta: dict, task_detail: dict, checks: dict | None = None) -> dict:
    checks = checks or {}
    result = task_detail.get("result") or {}
    summary = result.get("plainSummary") or {}
    changes = [
        {"path": change["path"], "oldPath": change.get("oldPath"), "status": change.get("status"),
         "additions": change.get("additions", 0), "deletions": change.get("deletions", 0),
         "binary": bool(change.get("binary")), "diff": change.get("diff", ""),
         "diffTruncated": bool(change.get("diffTruncated"))}
        for change in result.get("fileChanges", [])
    ]
    payload = {
        "schemaVersion": "impact-trace-export-v1",
        "exportedAt": datetime.now(timezone.utc).isoformat(),
        "generatedWithoutModelCall": True,
        "project": {key: project_meta.get(key) for key in ("id", "name", "description")},
        "task": _task(task_detail, result),
        "fileChanges": changes,
        "flowComparisons": [_flow(flow) for flow in result.get("flowComparisons", [])],
        "impactRadius": [_impact(item) for item in result.get("impactRadius", [])],
        "diagnostics": _diagnostics(task_detail, result, checks),
        "existingTests": checks.get("existingTests", result.get("existingTests", [])),
        "existingTestsNote": "静态发现的已有测试，平台未执行。",
        "suggestedTests": checks.get("suggestedTests", summary.get("testSuggestions", [])),
        "suggestedTestsNote": "模型或启发式分析给出的建议，尚未验证是否已有对应测试。",
        "coverage": checks.get("coverage"),
        "coverageNote": "覆盖率来自目标仓库导入报告，非平台自身覆盖率。",
        "explanation": _explanation(summary, result),
        "reviews": [_review(review) for review in task_detail.get("reviews", [])],
    }
    return _redact(payload, (project_meta.get("repository_path"),))


_LABELS = {
    "id": "ID", "name": "名称", "description": "描述", "title": "标题", "taskType": "任务类型",
    "taskTypeLabel": "类型说明", "userPrompt": "用户任务描述", "createdAt": "创建时间",
    "status": "状态", "statusLabel": "状态说明", "llmStatus": "模型状态", "llmStatusLabel": "模型状态说明",
    "baseRef": "基准引用", "headRef": "目标引用", "baseSha": "基准 SHA", "headSha": "目标 SHA",
    "baseTipSha": "基准分支尖端 SHA", "provided": "是否提供", "source": "来源",
    "missingStages": "缺失阶段", "note": "说明", "oldPath": "原路径", "path": "路径",
    "additions": "新增行数", "deletions": "删除行数", "binary": "二进制文件", "diffTruncated": "差异已截断",
    "symbolName": "符号名", "moduleId": "模块", "beforeSteps": "修改前步骤", "afterSteps": "修改后步骤",
    "stepNo": "步骤", "what": "操作", "why": "原因", "howPlain": "实现", "changeTag": "变更类型",
    "flowGraph": "流程图变更统计与提示", "ambiguous": "歧义", "foldedSyntax": "折叠语法",
    "distance": "传播跳数", "alsoChanged": "同步变更", "chain": "传播链", "reason": "原因",
    "anchor": "源码锚点", "anchors": "源码锚点", "revision": "版本",
    "changedFileCount": "变更文件数", "changedFlowCount": "变更流程数", "impactCount": "影响数量",
    "parseErrorFiles": "解析失败文件数", "parseErrorFilePaths": "解析失败路径", "skippedFiles": "跳过的文件",
    "unresolvedCallCount": "未解析调用数", "unresolvedCalls": "未解析调用", "truncated": "已截断",
    "truncationReason": "截断原因", "report": "报告元数据", "overallLineRate": "整体行覆盖率",
    "overallBranchRate": "整体分支覆盖率", "changedLineRate": "变更行覆盖率",
    "changedExecutableCount": "变更可执行行数", "changedCoveredCount": "已覆盖变更行数",
    "uncoveredFiles": "存在未覆盖行的文件", "missingFiles": "报告缺失文件",
    "changedExecutableLines": "变更可执行行", "coveredChangedLines": "已覆盖变更行",
    "uncoveredChangedLines": "未覆盖变更行", "source_name": "报告来源", "scope": "覆盖范围",
    "format": "报告格式", "collected_at": "采集时间", "created_at": "导入时间",
    "mode": "解释方式", "model": "模型", "headline": "摘要", "beforeVsAfter": "修改前后对比",
    "llmError": "模型错误", "promptVersion": "提示词版本", "latencyMs": "耗时（毫秒）",
    "usage": "用量", "detail": "细节", "authorUsername": "审核人", "verdict": "结论",
    "verdictLabel": "结论说明", "comment": "审核意见", "testStatus": "手动测试状态",
    "testStatusLabel": "测试状态说明", "testNotes": "测试说明", "testStatusNote": "记录方式",
}


def _value(value, key=""):
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if key.endswith(("Rate", "_rate")) and isinstance(value, (float, int)):
        return f"{value}%"
    if isinstance(value, dict) and "line" in value and "path" in value and "revision" in value:
        end = f"–{value['end']}" if value.get("end") else ""
        return f"{value['revision']} · {value['path']}:{value['line']}{end} {value.get('label', '')}".strip()
    return str(value).replace("<", "&lt;").replace("\n", "\n  ")


def _bullets(data, indent=""):
    """Render structured evidence, including provider-specific test and graph details."""
    if not data:
        yield indent + "- 无"
        return
    entries = data.items() if isinstance(data, dict) else (("", item) for item in data)
    for key, item in entries:
        label = f"**{_LABELS.get(key, key)}** " if key else ""
        prefix = indent + "- " + label
        if isinstance(item, list) and all(isinstance(n, int) for n in item):
            yield prefix + (", ".join(map(str, item)) or "无")
        elif isinstance(item, (dict, list)) and key not in ("anchor",):
            if isinstance(item, dict) and {"revision", "path", "line"} <= item.keys():
                yield prefix + _value(item)
            else:
                yield prefix.rstrip()
                yield from _bullets(item, indent + "  ")
        else:
            yield prefix + _value(item, key)


def _fenced(text, language=""):
    fence = max(["~~~", *re.findall(r"~{3,}", text)], key=len) + "~"
    return f"\n{fence}{language}\n{text}\n{fence}\n"


def export_task_markdown(project_meta: dict, task_detail: dict, checks: dict | None = None) -> str:
    report = export_task_json(project_meta, task_detail, checks)
    task = report["task"]
    log = task.pop("rawLog")
    versions = {key: task.pop(key) for key in ("baseRef", "headRef", "baseSha", "headSha", "baseTipSha")}
    lines = [
        "# 变更影响分析报告", "",
        f"- **导出格式** {report['schemaVersion']}",
        f"- **导出时间（UTC）** {report['exportedAt']}",
        "- **生成方式** 仅使用已有分析结果，导出未调用模型。",
        "", "## 项目信息", "", *_bullets(report["project"]),
        "", "## 任务信息", "", *_bullets(task),
        "", "### 固定提交版本", "", *_bullets(versions),
        "", "### 原始操作记录", "",
    ]
    content = log.pop("content")
    lines.extend(_bullets(log))
    if content:
        lines.append(_fenced(content))

    for key, heading, title in (
        ("fileChanges", "文件变更清单", "path"),
        ("flowComparisons", "流程变化摘要", "plainTitle"),
        ("impactRadius", "影响传播路径", "plainName"),
    ):
        lines.extend(["", f"## {heading}", ""])
        if not report[key]:
            lines.append("无")
        for entry in report[key]:
            lines.extend([f"### {_value(entry.pop(title))}", ""])
            diff = entry.pop("diff", "")
            lines.extend(_bullets(entry))
            if diff:
                lines.append(_fenced(diff, "diff"))

    lines.extend(["", "## 诊断与解析缺口", "", *_bullets(report["diagnostics"])])
    for key, heading in (("existingTests", "已有测试"), ("suggestedTests", "建议测试"),
                         ("coverage", "覆盖率检查")):
        lines.extend(["", f"## {heading}", "", report[key + "Note"], ""])
        if key == "coverage" and report[key] is None:
            lines.append("未提供覆盖率检查结果。")
        else:
            lines.extend(_bullets(report[key]))

    explanation = report["explanation"]
    risks = explanation.pop("riskPoints")
    lines.extend(["", "## 模型与启发式解释", "", *_bullets(explanation),
                  "", "### 风险点", "", *_bullets(risks), "", "## 审核记录", ""])
    if not report["reviews"]:
        lines.append("暂无审核记录。")
    for index, review in enumerate(report["reviews"], 1):
        lines.extend([f"### 审核 {index}", "", *_bullets(review), ""])
    return "\n".join(lines).rstrip() + "\n"
