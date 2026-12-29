import json
import socket
from copy import deepcopy
from datetime import datetime, timedelta

import httpx
import pytest

from app import llm_service
from app.export_service import export_task_json, export_task_markdown, redact_text


@pytest.fixture
def analysis():
    project = {
        "id": 7, "name": "订单服务", "description": "检查订单处理",
        "repository_path": r"D:\WorkSpace\Private Repo", "owner_id": 1,
    }
    anchor = {"path": "backend/app/main.py", "line": 18, "end": 21, "label": "submit"}
    task = {
        "id": 9, "task_type": "pull_request", "title": "检查提交校验", "user_prompt": "核对失败路径",
        "created_at": 1740000000, "base_ref": "main", "head_ref": "fix/orders",
        "base_sha": "aaa1111", "head_sha": "bbb2222", "base_tip_sha": "ccc3333",
        "status": "partial", "llm_status": "generated",
        "raw_log": "执行了静态分析", "raw_log_source": "本地终端", "missing_stages": ["部署"],
        "result": {
            "baseTipSha": "old-tip",
            "rawLogMeta": {"source": "历史终端", "missingStages": ["修改前记录"]},
            "fileChanges": [{
                "path": anchor["path"], "oldPath": "backend/app/old.py", "status": "renamed",
                "binary": False, "additions": 2, "deletions": 1, "diff": "-old\n+updated\n+guard",
            }],
            "flowComparisons": [{
                "id": "f1", "plainTitle": "提交订单", "symbolName": "submit", "moduleId": "orders",
                "status": "modified", "path": anchor["path"],
                "beforeSteps": [{"stepNo": 1, "what": "读取订单", "anchors": [anchor]}],
                "afterSteps": [{"stepNo": 1, "what": "校验订单", "anchors": [anchor], "changeTag": "added"}],
                "flowGraph": {"stats": {"addedNodes": 2}, "ambiguous": ["条件待确认"], "foldedSyntax": ["推导式"]},
            }],
            "impactRadius": [{
                "id": "f2", "plainName": "下单入口", "symbolName": "buy", "moduleId": "api",
                "distance": 2, "alsoChanged": True, "chain": "submit → save → buy",
                "reason": "间接调用", "anchor": {**anchor, "revision": "base"},
            }],
            "diagnostics": {"changedFileCount": 1, "changedFlowCount": 1, "impactCount": 1,
                            "parseErrorFiles": 1, "parseErrorFilePaths": ["broken.py"], "truncated": False},
            "existingTests": ["legacy_test.py"],
            "plainSummary": {
                "mode": "llm", "model": "demo-model", "headline": "新增校验步骤",
                "beforeVsAfter": "写入前先校验", "llmError": None, "promptVersion": "v2",
                "latencyMs": 521, "usage": {"total_tokens": 123},
                "riskPoints": [{"title": "旧订单", "detail": "缺少状态字段", "anchors": [anchor]}],
                "testSuggestions": ["模拟空订单"],
            },
        },
        "reviews": [
            {"id": 2, "author_username": "alice", "created_at": 1740000100, "verdict": "approved",
             "comment": "已核实", "test_status": "passed", "test_notes": "本地运行通过"},
            {"id": 1, "author_username": "bob", "created_at": 1740000030, "verdict": "needs_work",
             "comment": "补充用例", "test_status": "blocked", "test_notes": "缺少样例"},
        ],
    }
    checks = {
        "diagnostics": {"skippedFiles": [{"path": "blob.bin", "reason": "二进制"}],
                        "unresolvedCallCount": 1, "unresolvedCalls": ["dynamic_call"],
                        "truncated": True, "truncationReason": "超过分析上限"},
        "existingTests": [{"path": "tests/test_main.py", "name": "test_order"}],
        "suggestedTests": ["校验未知状态"],
        "coverage": {
            "status": "partial", "statusLabel": "覆盖范围不完整", "reason": "缺少部分源码",
            "report": {"id": 5, "project_id": 7, "revision": "bbb2222", "source_name": "CI 导入",
                       "format": "coverage_json", "scope": "backend", "collected_at": 1740000020,
                       "line_rate": 76.5, "branch_rate": 62.0, "lines_covered": 153, "lines_valid": 200,
                       "branches_covered": 62, "branches_valid": 100, "file_count": 3, "created_at": 1740000022},
            "overallLineRate": 76.5, "overallBranchRate": 62.0, "changedLineRate": 50.0,
            "changedCoveredCount": 1, "changedExecutableCount": 2, "missingFiles": ["absent.py"],
            "uncoveredFiles": [{"path": anchor["path"], "changedExecutableLines": [18, 21],
                                "coveredChangedLines": [18], "uncoveredChangedLines": [21], "changedLineRate": 50.0}],
        },
    }
    return project, task, checks


def test_json_export_preserves_evidence_and_separates_sources(analysis):
    project, task, checks = analysis
    before = deepcopy(analysis)
    data = export_task_json(project, task, checks)
    assert data["schemaVersion"] == "impact-trace-export-v1"
    assert data["generatedWithoutModelCall"] is True
    assert datetime.fromisoformat(data["exportedAt"]).utcoffset() == timedelta(0)
    assert data["project"] == {"id": 7, "name": "订单服务", "description": "检查订单处理"}
    info = data["task"]
    assert (info["id"], info["title"], info["createdAt"], info["userPrompt"]) == (
        9, "检查提交校验", 1740000000, "核对失败路径")
    assert (info["taskType"], info["taskTypeLabel"]) == ("pull_request", "合并请求")
    assert (info["baseRef"], info["headRef"]) == ("main", "fix/orders")
    assert (info["baseSha"], info["headSha"], info["baseTipSha"]) == ("aaa1111", "bbb2222", "ccc3333")
    assert (info["status"], info["statusLabel"]) == ("partial", "部分完成")
    assert (info["llmStatus"], info["llmStatusLabel"]) == ("generated", "已生成")
    log = info["rawLog"]
    assert log["provided"] and log["content"] == task["raw_log"]
    assert log["source"] == "本地终端" and log["missingStages"] == ["部署"]
    assert "模型事后解释" in log["note"]
    assert data["fileChanges"] == [{**task["result"]["fileChanges"][0], "diffTruncated": False}]
    flow = data["flowComparisons"][0]
    assert flow["plainTitle"] == "提交订单" and flow["symbolName"] == "submit"
    assert flow["beforeSteps"][0]["anchors"][0]["revision"] == "base"
    assert flow["afterSteps"][0]["anchors"][0]["revision"] == "head"
    assert flow["flowGraph"] == task["result"]["flowComparisons"][0]["flowGraph"]
    assert data["impactRadius"] == task["result"]["impactRadius"]
    assert data["diagnostics"] == {**task["result"]["diagnostics"], **checks["diagnostics"]}
    assert data["existingTests"] == checks["existingTests"]
    assert data["suggestedTests"] == checks["suggestedTests"]
    assert "未执行" in data["existingTestsNote"] and "启发式" in data["suggestedTestsNote"]
    assert data["coverage"] == checks["coverage"] and "目标仓库" in data["coverageNote"]
    summary = data["explanation"]
    for key in ("mode", "model", "headline", "beforeVsAfter", "llmError", "promptVersion", "latencyMs", "usage"):
        assert summary[key] == task["result"]["plainSummary"][key]
    assert summary["riskPoints"][0]["anchors"][0]["revision"] == "head"
    assert [r["authorUsername"] for r in data["reviews"]] == ["alice", "bob"]
    for entry, source in zip(data["reviews"], task["reviews"]):
        assert entry["createdAt"] == source["created_at"] and entry["comment"] == source["comment"]
        assert entry["testStatus"] == source["test_status"] and entry["testNotes"] == source["test_notes"]
        assert entry["verdict"] == source["verdict"] and entry["testStatusNote"] == "手动记录，平台未执行"
    assert data["reviews"][1]["verdictLabel"] == "需修改" and data["reviews"][0]["testStatusLabel"] == "测试通过"
    assert before == analysis


def test_markdown_includes_all_sections_and_evidence(analysis):
    before = deepcopy(analysis)
    text = export_task_markdown(*analysis)
    for heading in ("项目信息", "任务信息", "固定提交版本", "原始操作记录", "文件变更清单",
                    "流程变化摘要", "影响传播路径", "诊断与解析缺口", "已有测试", "建议测试",
                    "覆盖率检查", "模型与启发式解释", "风险点", "审核记录"):
        assert f"## {heading}" in text
    for item in (
        "impact-trace-export-v1", "UTC", "未调用模型", "订单服务", "检查订单处理", "核对失败路径",
        "aaa1111", "bbb2222", "ccc3333", "fix/orders", "部分完成", "已生成", "执行了静态分析",
        "本地终端", "部署", "模型事后解释", "backend/app/old.py", "-old\n+updated\n+guard",
        "提交订单", "读取订单", "校验订单", "addedNodes", "条件待确认", "推导式",
        "下单入口", "间接调用", "submit → save → buy", "base · backend/app/main.py:18–21",
        "broken.py", "blob.bin", "dynamic_call", "超过分析上限", "静态发现", "启发式",
        "目标仓库导入报告", "非平台自身覆盖率", "覆盖范围不完整", "CI 导入", "76.5%", "62.0%", "50.0%",
        "未覆盖变更行", "18, 21", "absent.py", "demo-model", "新增校验步骤", "写入前先校验",
        "旧订单", "缺少状态字段", "head · backend/app/main.py:18", "v2", "521", "total_tokens", "123",
        "alice", "bob", "需修改", "受阻", "缺少样例", "补充用例", "测试通过", "本地运行通过", "已核实",
    ):
        assert item in text
    assert text.count("手动记录，平台未执行") == 2
    assert text.index("## 已有测试") < text.index("test_order") < text.index("## 建议测试") < text.index("校验未知状态")
    assert before == analysis


def test_optional_checks_log_and_result_fallbacks(analysis):
    project, task, _ = analysis
    for key in ("raw_log_source", "missing_stages", "base_tip_sha", "status", "llm_status"):
        del task[key]
    task["result"].update(status="completed", llmStatus="failed")
    task["result"]["plainSummary"].update(mode="heuristic", llmError="模型不可用")
    data = export_task_json(project, task)
    assert data["task"]["baseTipSha"] == "old-tip"
    assert data["task"]["rawLog"]["source"] == "历史终端"
    assert data["task"]["rawLog"]["missingStages"] == ["修改前记录"]
    assert data["task"]["status"] == "completed" and data["task"]["llmStatus"] == "failed"
    assert data["existingTests"] == ["legacy_test.py"] and data["suggestedTests"] == ["模拟空订单"]
    assert data["coverage"] is None
    text = export_task_markdown(project, task)
    assert "模型不可用" in text and "未提供覆盖率检查结果" in text
    del task["result"]["rawLogMeta"]
    assert export_task_json(project, task)["task"]["rawLog"]["source"] == "人工附加（未声明来源）"


@pytest.mark.parametrize("value", ["", " \r\n", None])
def test_missing_raw_log_never_uses_summary_as_process_record(value):
    task = {"raw_log": value, "result": {"plainSummary": {"headline": "事后总结"}}}
    data = export_task_json({}, task)
    log = data["task"]["rawLog"]
    assert log["provided"] is False and log["content"] == ""
    assert log["source"] == "未提供" and log["missingStages"]
    assert data["reviews"] == [] and data["coverage"] is None
    text = export_task_markdown({}, task)
    assert "原始操作过程记录" in text and "暂无审核记录" in text
    assert "事后总结" not in text.split("## 文件变更清单")[0]


def test_every_export_section_is_redacted_but_relative_paths_and_urls_survive(analysis):
    project, task, checks = analysis
    project["description"] = r"位于 D:/WorkSpace/Private Repo/app https://example.com/home/demo"
    task["user_prompt"] = r"目录 C:\Users\PrivateName\src，路径 /home/private-account/project"
    task["raw_log"] = "D:\\WorkSpace\\Private Repo\\tests\nAuthorization: Bearer secret-auth.321=="
    task["result"]["fileChanges"][0]["diff"] = (
        "--- a/foo.py\n+++ b/foo.py\n-old = '/repositories/secret-dir/private'\n"
        "+key = 'sk-proj-private123'\n+path = 'D:/WorkSpace/Private Repo/data'\n"
        "+url = 'https://example.org/path/to/index?q=1'\n"
    )
    task["result"]["impactRadius"][0]["reason"] = "ghp_hiddenvalue or github_pat_hiddenvalue"
    task["result"]["plainSummary"]["llmError"] = "api_key=hiddenvalue"
    task["result"]["plainSummary"]["riskPoints"][0]["detail"] = "api-key: hiddenvalue"
    task["result"]["flowComparisons"][0]["flowGraph"]["notes"] = {"repository_path": "never-export"}
    checks["coverage"]["report"]["source_name"] = "D:/WorkSpace/localonly/example"
    checks["diagnostics"]["unresolvedCalls"] = [{"api_key": "hiddenvalue", "AIzahiddenvalue": "tinydb/table.py"}]
    task["reviews"][0]["comment"] = r"C:\Users\LocalOnly\file.txt sk-ant-hiddenvalue"
    task["reviews"][1]["test_notes"] = r"/var/localonly/secret.txt D:\WorkSpace\Private Repo"
    data = export_task_json(*analysis)
    assert data["diagnostics"]["unresolvedCalls"][0]["api_key"] == "[REDACTED_SECRET]"
    for text in (json.dumps(data, ensure_ascii=False), export_task_markdown(*analysis)):
        assert "[REDACTED_PATH]" in text and "Bearer [REDACTED_SECRET]" in text
        for private in ("repository_path", "never-export", "WorkSpace", "Users", "Private Repo", "PrivateName",
                        "/home/private-account", "/repositories", "secret-dir", "localonly", "sk-proj",
                        "sk-ant-", "secret-auth", "private123", "hiddenvalue"):
            assert private.lower() not in text.lower()
        for public in ("backend/app/main.py", "tinydb/table.py", "a/foo.py", "b/foo.py",
                       "https://example.com/home/demo", "https://example.org/path/to/index?q=1"):
            assert public in text


@pytest.mark.parametrize("path", [
    r"C:\Users\Example\test", "D:/WorkSpace/app/config", "/repositories/x", "/home/u", "/Users/u",
    "/var/a", "/opt/b", "/etc/secret", "/tmp/x", "/srv/api", "/mnt/d/file", "/root/k",
    "/workspace/src", "/custom-root/path", r"\\host\share\file",
])
def test_absolute_paths(path):
    assert redact_text(path) == "[REDACTED_PATH]"


def test_extra_paths_and_quoted_paths():
    text = r"""'C:\Program Files\my app\data' and /Users/Team/Private Project and \Users\Team\Private Project"""
    result = redact_text(text, ("/Users/Team/Private Project/",))
    assert result == "'[REDACTED_PATH]' and [REDACTED_PATH] and [REDACTED_PATH]"
    assert redact_text("src/home/x.py ./pkg/file ../lib/a ../app/main.py") == "src/home/x.py ./pkg/file ../lib/a ../app/main.py"


def test_repo_root_is_matched_as_a_path_not_part_of_a_name_or_url():
    text = "path:/repositories/team /repo/key src/repo/module.py https://example.org/repo/doc"
    assert redact_text(text, ("/repo",)) == (
        "path:[REDACTED_PATH] [REDACTED_PATH] src/repo/module.py https://example.org/repo/doc"
    )


@pytest.mark.parametrize("credential", [
    "sk-hiddenvalue", "sk-proj-hiddenvalue", "sk-ant-api03-hiddenvalue", "AIzaHiddenValue",
    "ghp_hiddenvalue", "github_pat_12_hiddenvalue", "api_key=hiddenvalue", "API-KEY: hiddenvalue",
    '"api_key": "hiddenvalue"', "apiKey = 'hiddenvalue'", "bearer hiddenvalue.A+/==",
])
def test_secrets(credential):
    result = redact_text(credential)
    assert "[REDACTED_SECRET]" in result and "hiddenvalue" not in result.lower()


def test_export_does_not_request_http_or_model(analysis, monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail("导出不能发起网络请求或重新生成模型解释")

    monkeypatch.setattr(httpx.Client, "send", deny)
    monkeypatch.setattr(httpx.AsyncClient, "send", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(llm_service, "explain_change_with_llm", deny)
    assert export_task_json(*analysis)["generatedWithoutModelCall"]
    assert "导出未调用模型" in export_task_markdown(*analysis)
