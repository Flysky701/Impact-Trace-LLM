"""Import target-repository coverage and intersect it with the head side of a diff."""

import json
import posixpath
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass, field

from .git_service import added_lines


def _path(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("覆盖率文件路径不能为空")
    path = posixpath.normpath(value.strip().replace("\\", "/"))
    if path in (".", "..", "/") or path.startswith("../"):
        raise ValueError("无效的覆盖率文件路径")
    return path


def _strip_source(path, sources):
    for source in sources:
        prefix = source.rstrip("/") + "/"
        if path.startswith(prefix) or (re.match(r"^[A-Za-z]:/", path)
                                       and path.lower().startswith(prefix.lower())):
            return path[len(prefix):]
    return path


def _relative_paths(paths):
    """Only infer roots for absolute paths. A shared relative package is significant."""
    absolute = defaultdict(list)
    for path in paths:
        if match := re.match(r"^(?:[A-Za-z]:)?/+", path):
            absolute[match.group().lower()].append((path, path[match.end():]))
        else:
            yield path, path
    for group in absolute.values():
        directories = {posixpath.dirname(local) for _, local in group}
        common = posixpath.commonpath(directories)
        dirs = common.lower().split("/") if common else []
        start = len(dirs)
        if "repo" in dirs:
            start = dirs.index("repo") + 1
        else:
            for i, directory in enumerate(dirs):
                if directory in ("workspace", "repositories", "repos", "projects"):
                    start = min(i + 2, len(dirs))
                    break
            else:
                # With only one directory, keep the potential package name.
                if len(directories) == 1:
                    start = max(0, start - 1)
        for path, local in group:
            yield path, "/".join(local.split("/")[start:])


def _integer(value, name, *, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} 必须是大于等于 {minimum} 的整数")
    return value


def _number(value, name, *, minimum=0):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+", value):
        raise ValueError(f"{name} 必须是整数")
    return _integer(int(value), name, minimum=minimum)


def _counts(covered, valid):
    if _integer(covered, "已覆盖数") > _integer(valid, "总数"):
        raise ValueError("已覆盖数不能超过总数")
    return covered, valid


def _rate(covered, valid):
    return round(100 * covered / valid, 2) if valid else None


@dataclass
class _File:
    covered: set[int] = field(default_factory=set)
    missed: set[int] = field(default_factory=set)
    branch_covered: int = 0
    branch_valid: int = 0

    def hit(self, line, hits):
        (self.covered if hits else self.missed).add(line)

    def merge(self, other):
        self.covered.update(other.covered)
        self.missed.update(other.missed)
        self.branch_covered += other.branch_covered
        self.branch_valid += other.branch_valid

    def result(self):
        return {
            "covered": sorted(self.covered),
            "missed": sorted(self.missed - self.covered),
            "branch_covered": self.branch_covered,
            "branch_valid": self.branch_valid,
        }


def _cobertura_file(node):
    data = _File()
    for line in node.findall("./lines/line"):
        data.hit(_number(line.get("number"), "number", minimum=1), _number(line.get("hits"), "hits"))
        condition = line.get("condition-coverage")
        if condition:
            match = re.search(r"\(\s*(\d+)\s*/\s*(\d+)\s*\)", condition)
            if not match:
                raise ValueError("无效的 condition-coverage 分支统计")
            covered, valid = _counts(*map(int, match.groups()))
            data.branch_covered += covered
            data.branch_valid += valid
    return data


def _jacoco_file(node):
    data = _File()
    for line in node.findall("line"):
        nr = _number(line.get("nr"), "nr", minimum=1)
        ci = _number(line.get("ci"), "ci")
        mi = _number(line.get("mi", "0"), "mi")
        if ci or mi:
            data.hit(nr, ci)
        cb = _number(line.get("cb", "0"), "cb")
        data.branch_covered += cb
        data.branch_valid += cb + _number(line.get("mb", "0"), "mb")
    return data


def _parse_xml(content):
    if re.search(r"<!DOCTYPE|<!ENTITY", content, re.I):
        raise ValueError("覆盖率 XML 禁止包含 DOCTYPE 或 ENTITY 声明")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError(f"无效的覆盖率 XML: {exc}") from exc
    for node in root.iter():
        node.tag = node.tag.rsplit("}", 1)[-1]
    sources = sorted((posixpath.normpath(s.text.strip().replace("\\", "/"))
                      for s in root.iterfind("./sources/source") if s.text and s.text.strip()),
                     key=len, reverse=True)
    files = defaultdict(_File)
    for node in root.iter("class"):
        if node.get("filename"):
            path = _strip_source(_path(node.get("filename")), sources)
            files[path].merge(_cobertura_file(node))
    for package in root.iter("package"):
        for node in package.findall("sourcefile"):
            path = posixpath.join(package.get("name", ""), _path(node.get("name")))
            files[_path(path)].merge(_jacoco_file(node))
    if not files and root.tag not in ("coverage", "report"):
        raise ValueError("无法识别覆盖率 XML 根标签")

    totals = {}
    for kind, plural in (("line", "lines"), ("branch", "branches")):
        covered, valid = root.get(f"{plural}-covered"), root.get(f"{plural}-valid")
        if covered is not None or valid is not None:
            totals[kind] = _counts(_number(covered, plural), _number(valid, plural))
        rate = root.get(f"{kind}-rate")
        if rate is not None:
            if not 0 <= float(rate) <= 1:
                raise ValueError(f"无效的 {kind}-rate")
            totals[f"{kind}_rate"] = round(float(rate) * 100, 2)
    for counter in root.findall("counter"):
        kind = counter.get("type", "").lower()
        if kind in ("line", "branch"):
            covered = _number(counter.get("covered"), "covered")
            totals[kind] = (covered, covered + _number(counter.get("missed"), "missed"))
    return files, totals


def _object(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} 必须是 JSON 对象")
    return value


def _array(value, name):
    if not isinstance(value, list):
        raise ValueError(f"{name} 必须是数组")
    return value


def _istanbul(record):
    data = _File()
    if "l" in record:
        for line, hits in _object(record["l"], "l").items():
            data.hit(_number(line, "line", minimum=1), _integer(hits, "hits"))
    else:
        statements = _object(record.get("statementMap"), "statementMap")
        hits = _object(record.get("s"), "s")
        if statements.keys() != hits.keys():
            raise ValueError("statementMap 与 s 的语句编号不匹配")
        for key, statement in statements.items():
            start = _object(_object(statement, "statement").get("start"), "start")
            data.hit(_integer(start.get("line"), "line", minimum=1), _integer(hits[key], "hits"))
    for counts in _object(record.get("b", {}), "b").values():
        for hit in _array(counts, "分支命中数"):
            data.branch_covered += int(_integer(hit, "分支命中数") > 0)
            data.branch_valid += 1
    return data


def _json_file(record):
    _object(record, "文件覆盖率")
    if "statementMap" in record or "l" in record:
        return _istanbul(record)
    data = _File()
    if "executed_lines" in record or "missing_lines" in record:
        keys = ("executed_lines", "missing_lines")
        summary = _object(record.get("summary", {}), "summary")
        if "covered_branches" in summary or "num_branches" in summary:
            branches = _counts(summary.get("covered_branches"), summary.get("num_branches"))
        else:
            executed = _array(record.get("executed_branches", []), "executed_branches")
            missing = _array(record.get("missing_branches", []), "missing_branches")
            for arc in executed + missing:
                # coverage.py uses negative endpoints for exits.
                if len(_array(arc, "分支")) != 2 or any(type(n) is not int for n in arc):
                    raise ValueError("无效的分支端点")
            branches = len(executed), len(executed) + len(missing)
    elif "covered" in record or "missed" in record:
        keys = ("covered", "missed")
        branches = _counts(record.get("branches_covered", record.get("branch_covered", 0)),
                           record.get("branches_valid", record.get("branch_valid", 0)))
    else:
        raise ValueError("未知的 JSON 文件覆盖率结构")
    for key, lines in zip(keys, (data.covered, data.missed)):
        lines.update(_integer(line, key, minimum=1) for line in _array(record.get(key, []), key))
    data.branch_covered, data.branch_valid = branches
    return data


def _parse_json(content):
    try:
        root = _object(json.loads(content), "覆盖率 JSON 根节点")
    except json.JSONDecodeError as exc:
        raise ValueError(f"无效的覆盖率 JSON: {exc}") from exc
    entries = _object(root.get("files", root), "files")
    if not entries:
        raise ValueError("覆盖率 JSON 没有文件")
    files = defaultdict(_File)
    for path, record in entries.items():
        if "files" not in root and not (isinstance(record, dict) and ("statementMap" in record or "l" in record)):
            raise ValueError("未知的覆盖率 JSON 结构")
        files[_path(path)].merge(_json_file(record))
    totals = {}
    summary = _object(root.get("totals", {}), "totals")
    for kind, key, total in (("line", "covered_lines", "num_statements"),
                             ("branch", "covered_branches", "num_branches")):
        if key in summary and total in summary:
            totals[kind] = _counts(summary[key], summary[total])
    return files, totals


def parse_coverage_payload(content: str, fmt: str = "auto") -> dict:
    if not isinstance(content, str) or not (content := content.strip().lstrip("\ufeff").strip()):
        raise ValueError("覆盖率内容必须是非空字符串")
    if fmt == "auto":
        fmt = "cobertura_xml" if content.startswith("<") else "coverage_json"
    if fmt == "cobertura_xml":
        raw, totals = _parse_xml(content)
    elif fmt == "coverage_json":
        raw, totals = _parse_json(content)
    else:
        raise ValueError("不支持的覆盖率格式，请使用 auto、cobertura_xml 或 coverage_json")

    merged = defaultdict(_File)
    for path, relative in _relative_paths(raw):
        merged[relative].merge(raw[path])
    files = {path: data.result() for path, data in merged.items()}
    covered = sum(len(data["covered"]) for data in files.values())
    valid = covered + sum(len(data["missed"]) for data in files.values())
    branch_hits = sum(data["branch_covered"] for data in files.values())
    branches = sum(data["branch_valid"] for data in files.values())
    result = {"format": fmt, "file_count": len(files), "files": files}
    for kind, plural, default in (("line", "lines", (covered, valid)),
                                  ("branch", "branches", (branch_hits, branches))):
        hits, total = totals.get(kind, default)
        result[f"{plural}_covered"] = hits
        result[f"{plural}_valid"] = total
        # Prefer exact counters to possibly rounded XML rates.
        rate = _rate(hits, total)
        if total and kind not in totals:
            rate = totals.get(f"{kind}_rate", rate)
        result[f"{kind}_rate"] = rate
    return result


_BINARY = re.compile(r"^(?:Binary files .* differ|GIT binary patch)\r?$", re.M)


def extract_changed_head_lines(file_changes: list[dict]) -> dict[str, list[int]]:
    changed = defaultdict(set)
    for change in file_changes:
        if change.get("status") == "deleted" or change.get("binary"):
            continue
        path = _path(change["path"])
        lines = change.get("changedHeadLines")
        if isinstance(lines, list):
            changed[path].update(line for line in lines if type(line) is int and line > 0)
            continue

        diff = change.get("diff") or ""
        if _BINARY.search(diff):
            continue
        # Older comparisons folded the preview without a diffTruncated flag.
        truncated = change.get("diffTruncated") or "\n... 其余 " in diff
        additions = change.get("additions")
        if truncated and change.get("status") == "added" and type(additions) is int and additions > 0:
            changed[path].update(range(1, additions + 1))
        elif diff.strip() and not (truncated and change.get("after")):
            changed[path].update(added_lines(diff))
        else:
            for interval in change.get("after") or []:
                if isinstance(interval, (list, tuple)) and len(interval) == 2:
                    start, end = interval
                    if type(start) is int and type(end) is int and 0 < start <= end:
                        changed[path].update(range(start, end + 1))
    return {path: sorted(lines) for path, lines in changed.items() if lines}


_SOURCE_EXTENSIONS = {
    ".py", ".pyw", ".kt", ".kts", ".java", ".scala", ".groovy", ".js", ".jsx", ".mjs", ".cjs",
    ".ts", ".tsx", ".mts", ".cts", ".vue", ".svelte", ".go", ".rs", ".rb", ".php", ".swift",
    ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".cs", ".dart", ".lua", ".ex", ".exs",
}


def _production_source(path):
    *dirs, name = path.lower().split("/")
    if any(d in {"test", "tests", "__tests__", "androidtest", "commontest", "spec", "specs",
                 "testfixtures", "integrationtest", "jvmtest"} for d in dirs):
        return False
    stem, ext = posixpath.splitext(name)
    return (ext in _SOURCE_EXTENSIONS and not name.endswith((".d.ts", ".gradle.kts"))
            and stem not in ("conftest", "test", "tests", "setup")
            and not stem.startswith(("test_", "test-", "spec_"))
            and not stem.endswith(("_test", "_tests", ".test", ".spec", "_spec", ".config"))
            and not re.search(r"(?:Tests?|Spec)\.[^.]+$", path))


def _same_revision(head, revision):
    head, revision = (head or "").strip().lower(), (revision or "").strip().lower()
    if not head or not revision:
        return False
    if head == revision:
        return True
    return (all(re.fullmatch(r"[a-f0-9]{7,}", sha) for sha in (head, revision))
            and (head.startswith(revision) or revision.startswith(head)))


def _find_file(files, path):
    if path in files:
        return files[path]
    matches = [file for key, file in files.items()
               if key.endswith("/" + path) or path.endswith("/" + key)]
    return matches[0] if len(matches) == 1 else None


_REPORT_FIELDS = (
    "id", "project_id", "revision", "source_name", "format", "scope", "collected_at",
    "line_rate", "branch_rate", "lines_covered", "lines_valid", "branches_covered",
    "branches_valid", "file_count", "created_at",
)


def evaluate_task_coverage(task_head_sha: str, file_changes: list[dict], reports: list[dict]) -> dict:
    result = {
        "status": "not_imported", "statusLabel": "未导入",
        "reason": "尚未导入目标仓库的覆盖率报告。", "report": None,
        "overallLineRate": None, "overallBranchRate": None, "changedLineRate": None,
        "changedExecutableCount": 0, "changedCoveredCount": 0,
        "uncoveredFiles": [], "missingFiles": [],
    }
    if (task_head_sha or "").strip().upper() == "WORKTREE":
        result.update(status="not_applicable", statusLabel="不适用",
                      reason="工作区预审无固定提交 SHA，不绑定覆盖率报告。")
        return result
    if not reports:
        return result
    ordered = sorted(reports, key=lambda r: (r.get("created_at", 0), r["id"]), reverse=True)
    match = next((r for r in ordered if _same_revision(task_head_sha, r.get("revision"))), None)
    report = match or ordered[0]
    result["report"] = {key: report[key] for key in _REPORT_FIELDS if key in report}
    if match is None:
        result.update(status="revision_mismatch", statusLabel="版本不匹配",
                      reason="已导入的报告均不匹配任务的目标版本，无法评估本次变更。")
        return result

    result["overallLineRate"] = report.get("line_rate")
    result["overallBranchRate"] = report.get("branch_rate")
    files = report["files"]
    if isinstance(files, str):
        files = json.loads(files)
    files = {_path(key): value for key, value in files.items()}
    for path, lines in extract_changed_head_lines(file_changes).items():
        data = _find_file(files, path)
        if data is None:
            if _production_source(path):
                result["missingFiles"].append(path)
            continue
        covered = set(lines).intersection(data["covered"])
        missed = set(lines).intersection(data["missed"]) - covered
        executable = covered | missed
        result["changedExecutableCount"] += len(executable)
        result["changedCoveredCount"] += len(covered)
        if missed:
            result["uncoveredFiles"].append({
                "path": path,
                "changedExecutableLines": sorted(executable),
                "coveredChangedLines": sorted(covered),
                "uncoveredChangedLines": sorted(missed),
                "changedLineRate": _rate(len(covered), len(executable)),
            })

    result["uncoveredFiles"].sort(key=lambda f: (-len(f["uncoveredChangedLines"]), f["path"]))
    result["missingFiles"].sort()
    result["changedLineRate"] = _rate(result["changedCoveredCount"], result["changedExecutableCount"])
    if result["missingFiles"]:
        result.update(status="partial", statusLabel="覆盖范围不完整",
                      reason="报告未包含部分变更源码文件，覆盖范围不完整。变更行指标仅统计已匹配的文件。")
    elif not result["changedExecutableCount"]:
        result.update(status="not_applicable", statusLabel="不适用",
                      reason="目标版本的变更行中没有可执行行。")
    else:
        result.update(status="matched", statusLabel="版本匹配",
                      reason="报告匹配目标版本，变更行覆盖率仅统计新增或修改的可执行行。")
    return result
