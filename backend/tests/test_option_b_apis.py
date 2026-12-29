import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_mock_engine, inspect, select

from app import git_service as git, llm_service, models, repo_analyzer
from app.main import task_detail_json
from app.models import AnalysisTask, ChatMessage, CoverageReport, LoginSession, ReviewRecord, database
from conftest import create_project, login
from test_server_projects import create_client, server_settings


DIAGNOSTICS = {
    "changedFileCount", "changedFlowCount", "impactCount", "parseErrorFiles", "parseErrorFilePaths",
    "skippedFiles", "unresolvedCallCount", "unresolvedCalls", "truncated", "truncationReason",
}
REPORT_FIELDS = {
    "id", "project_id", "revision", "source_name", "format", "scope", "collected_at",
    "line_rate", "branch_rate", "lines_covered", "lines_valid", "branches_covered",
    "branches_valid", "file_count", "created_at",
}
COVERAGE = {"revision": "HEAD", "content": json.dumps({
    "files": {"sample.py": {"executed_lines": [1], "missing_lines": [2]}},
})}
REVIEW = {"verdict": "attention", "comment": "检查边界条件", "test_status": "not_run", "test_notes": "仅静态走读"}


@pytest.fixture
def project_url(client, repository):
    return f"/api/projects/{create_project(client, repository)['id']}"


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setattr(llm_service, "get_llm_config", lambda *_: {"model": "mock", "api_key": "fake"})

    def answer(cfg, system, prompt, *, metadata):
        metadata["usage"] = {"total_tokens": 42}
        return json.dumps({
            "headline": "修改了返回值", "testSuggestions": ["验证返回值"],
            "anchors": [{"path": "sample.py", "line": 2}, {"path": "invented.py", "line": 1}],
        })

    call = Mock(side_effect=answer)
    monkeypatch.setattr(llm_service, "call_llm", call)
    return call


def analyze(client, url, **options):
    response = client.post(url + "/analyses", json={"title": "检查返回值", **options})
    assert response.status_code == 201, response.text
    task = response.json()
    return f"{url}/analyses/{task['id']}", task


def test_sqlite_migrates_old_analysis_and_normalizes_legacy_result(tmp_path):
    path = tmp_path / "legacy.db"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("""
            CREATE TABLE analysis_tasks (
                id INTEGER PRIMARY KEY, project_id INTEGER, created_by INTEGER, task_type TEXT, title TEXT,
                user_prompt TEXT, raw_log TEXT, base_ref TEXT, head_ref TEXT, base_sha TEXT, head_sha TEXT,
                status TEXT, llm_status TEXT, result_json TEXT, created_at INTEGER
            );
            INSERT INTO analysis_tasks VALUES (
                7, 1, 1, 'commit_compare', '旧报告', '', '旧记录', 'v1', 'v2', 'abc', 'def',
                'partial', 'not_requested',
                '{"fileChanges":[{"path":"a.py"}],"diagnostics":{"parseErrorFilePaths":["a.py"],
                  "unresolvedCalls":[{"caller":"run","target":"external","path":"a.py","line":3}]}}', 123
            );
        """)
    url = f"sqlite:///{path.as_posix()}"
    engine, sessions = database(url)
    try:
        inspector = inspect(engine)
        assert inspector.has_table("coverage_reports")
        assert {tuple(i["column_names"]) for i in inspector.get_indexes("coverage_reports")} == {
            ("revision",), ("project_id",),
        }
        fk, = inspector.get_foreign_keys("analysis_tasks")
        assert fk["constrained_columns"] == ["parent_task_id"] and fk["referred_table"] == "analysis_tasks"
        with sessions() as db:
            task = db.get(AnalysisTask, 7)
            assert (task.title, task.raw_log, task.created_at) == ("旧报告", "旧记录", 123)
            assert task.parent_task_id is None and task.llm_meta_json == "{}"
            assert task.error_message == task.raw_log_source == task.missing_stages == ""
            task.llm_meta_json = "broken"
            task.raw_log_source = "旧系统"
            db.commit()
    finally:
        engine.dispose()

    engine, sessions = database(url)
    try:
        with sessions() as db:
            task = db.get(AnalysisTask, 7)
            detail = task_detail_json(task, [])
            assert detail["raw_log_source"] == "旧系统" and detail["llm_meta"] == {}
            assert detail["existingTests"] == detail["result"]["existingTests"] == []
            diag = detail["diagnostics"]
            assert diag == detail["result"]["diagnostics"] and diag.keys() == DIAGNOSTICS
            assert diag["parseErrorFiles"] == diag["changedFileCount"] == 1
            assert diag["unresolvedCalls"][0]["revision"] == "head"
            assert "existingTests" not in json.loads(task.result_json)
    finally:
        engine.dispose()


def test_non_sqlite_schema_uses_portable_ddl():
    ddl = []
    engine = create_mock_engine("postgresql://", lambda statement, *_: ddl.append(str(statement)))
    with patch.object(models, "create_engine", return_value=engine) as create:
        assert database("postgresql://localhost/test")[0] is engine
    assert not create.call_args.kwargs
    assert any("CREATE TABLE coverage_reports" in sql for sql in ddl)
    assert all("PRAGMA" not in sql and "BEGIN IMMEDIATE" not in sql for sql in ddl)


def test_export_is_offline_redacted_and_includes_reviews_and_checks(client, project_url, repository, model):
    route, task = analyze(client, project_url, use_llm=True, raw_log=(
        f"{repository[0]} /home/alice/private/file.py sk-fake-token Bearer secret-token api_key=private-key"
    ))
    assert client.post(project_url + "/coverage", json=COVERAGE).status_code == 201
    login(client, "review")
    assert client.post(route + "/reviews", json=REVIEW).status_code == 201
    model.reset_mock()
    model.side_effect = AssertionError("导出不能调用模型")
    checks = client.get(route + "/checks").json()
    for fmt, extension, mime in (("markdown", "md", "text/markdown"), ("json", "json", "application/json")):
        response = client.get(route + "/export", params={"format": fmt})
        assert response.status_code == 200
        assert response.headers["content-type"] == f"{mime}; charset=utf-8"
        assert response.headers["content-disposition"] == f'attachment; filename="impact-report-{task["id"]}.{extension}"'
        text = response.text
        for private in (str(repository[0]), "sample repo", "/home/alice", "sk-", "secret-token", "private-key"):
            assert private not in text
        assert "[REDACTED_PATH]" in text and "[REDACTED_SECRET]" in text
        assert REVIEW["comment"] in text and REVIEW["test_notes"] in text
        if fmt == "markdown":
            assert "## 覆盖率检查" in text and "版本匹配" in text and "## 审核记录" in text
        else:
            report = response.json()
            assert report["generatedWithoutModelCall"] and "repository_path" not in report["project"]
            assert report["reviews"][0]["authorUsername"] == "review"
            for key in ("diagnostics", "coverage", "existingTests", "suggestedTests"):
                assert report[key] == checks[key]
            for key in ("model", "promptVersion", "latencyMs", "usage"):
                assert report["explanation"][key] == task["llm_meta"][key]
    assert client.get(route + "/export?format=pdf").status_code == 422
    model.assert_not_called()


@pytest.mark.parametrize("task_type", ["commit_compare", "pull_request"])
def test_coverage_includes_uncovered_line_beyond_diff_preview(client, project_url, repository, task_type):
    repo, _, base = repository
    (repo / "large.py").write_text("".join(f"item_{n} = {n}\n" for n in range(1, 101)), encoding="utf-8")
    git.git(repo, "add", "large.py")
    git.git(repo, "commit", "-qm", "Add one hundred executable lines")
    route, task = analyze(client, project_url, task_type=task_type, base_ref=base, head_ref="HEAD")
    change, = task["result"]["fileChanges"]
    assert change["diffTruncated"] is True and "item_100" not in change["diff"]
    assert change["changedHeadLines"] == list(range(1, 101))
    content = {"files": {"large.py": {"executed_lines": list(range(1, 100)), "missing_lines": [100]}}}
    client.post(project_url + "/coverage", json={"revision": "HEAD", "content": json.dumps(content)}).raise_for_status()
    coverage = client.get(route + "/checks").json()["coverage"]
    assert (coverage["changedExecutableCount"], coverage["changedCoveredCount"], coverage["changedLineRate"]) == (
        100, 99, 99.0,
    )
    assert coverage["uncoveredFiles"][0]["uncoveredChangedLines"] == [100]


def test_coverage_import_and_five_check_states(client, app, project_url, repository):
    repo, base, _ = repository
    (repo / "test_sample.py").write_text("def test_hello():\n    assert hello() == 2\n", encoding="utf-8")
    git.git(repo, "add", "test_sample.py")
    git.git(repo, "commit", "-qm", "Add test")
    head = git.resolve_revision(repo, "HEAD")
    route, task = analyze(client, project_url, base_ref=base)
    endpoint = project_url + "/coverage"

    def coverage():
        response = client.get(route + "/checks")
        assert response.status_code == 200
        checks = response.json()
        assert checks.keys() == {"task_id", "base_sha", "head_sha", "diagnostics", "existingTests",
                                 "suggestedTests", "coverage"}
        assert (checks["task_id"], checks["base_sha"], checks["head_sha"]) == (task["id"], base, head)
        assert checks["diagnostics"] == task["diagnostics"] == task["result"]["diagnostics"]
        assert checks["diagnostics"].keys() == DIAGNOSTICS
        assert checks["existingTests"] == task["existingTests"] == task["result"]["existingTests"]
        assert checks["existingTests"][0]["symbolName"] == "test_hello"
        assert checks["suggestedTests"] == task["result"]["plainSummary"]["testSuggestions"]
        assert checks["suggestedTests"] and all(isinstance(s, str) for s in checks["suggestedTests"])
        return checks["coverage"]

    reports = []

    def upload(**overrides):
        response = client.post(endpoint, json=COVERAGE | overrides)
        assert response.status_code == 201, response.text
        item = response.json()
        assert item.keys() == REPORT_FIELDS
        reports.append(item)
        return item

    for bad in ({"format": "csv"}, {"content": "bad"}, {"content": "<invalid"}, {"revision": "no-such-ref"}):
        assert client.post(endpoint, json=COVERAGE | bad).status_code == 422
    assert client.get(endpoint).json() == []
    assert coverage()["status"] == "not_imported"
    mismatch = upload(revision=" HEAD~2 ")
    assert mismatch["revision"] == base
    assert mismatch["source_name"] == "覆盖率报告" and mismatch["scope"] == "full"
    assert datetime.fromisoformat(mismatch["collected_at"]).utcoffset() == timedelta(0)
    assert coverage()["status"] == "revision_mismatch"

    xml = '<coverage><class filename="sample.py"><lines><line number="1" hits="1"/></lines></class></coverage>'
    item = upload(content=xml, source_name="CI", scope="unit", collected_at="2026-10-01T01:00:00Z")
    assert item["revision"] == head and item["format"] == "cobertura_xml"
    assert (item["source_name"], item["scope"], item["collected_at"]) == ("CI", "unit", "2026-10-01T01:00:00Z")
    assert coverage()["status"] == "not_applicable"
    upload(content=json.dumps({"files": {"other.py": {"covered": [1]}}}))
    partial = coverage()
    assert partial["status"] == "partial" and partial["missingFiles"] == ["sample.py"]

    item = upload(format="coverage_json", revision=head[:12])
    assert item["revision"] == head and item["line_rate"] == 50 and item["branch_rate"] is None
    matched = coverage()
    assert matched["status"] == "matched" and matched["report"] == item
    assert matched["changedLineRate"] == 0 and matched["changedExecutableCount"] == 1
    assert matched["uncoveredFiles"][0]["uncoveredChangedLines"] == [2]
    snapshot, _ = analyze(client, project_url, base_ref="HEAD", head_ref="WORKTREE")
    assert client.get(snapshot + "/checks").json()["coverage"]["status"] == "not_applicable"
    assert client.get(endpoint).json() == reports[::-1]
    with app.state.sessions() as db:
        files = json.loads(db.get(CoverageReport, item["id"]).payload_json)
        assert files["sample.py"]["missed"] == [2]

    other = f"/api/projects/{create_project(client, repository)['id']}"
    assert client.get(other + "/coverage").json() == []
    for suffix in ("checks", "export"):
        assert client.get(f"{other}/analyses/{task['id']}/{suffix}").status_code == 404


def test_ai_change_retry_preserves_reviewed_snapshot_and_inputs(client, project_url, repository, model):
    inputs = {
        "task_type": "ai_change", "title": "AI 修复", "user_prompt": "调整返回值", "raw_log": "检查入口",
        "raw_log_source": "编辑器记录", "missing_stages": "安装依赖", "base_ref": "HEAD~1", "head_ref": "HEAD",
    }
    route, task = analyze(client, project_url, **inputs, use_llm=True)
    assert task["status"] == "completed" and task["parent_task_id"] is None
    assert task["llm_status"] == "generated" and task["error_message"] == ""
    assert task["llm_meta"] == {
        "model": "mock", "promptVersion": llm_service.PROMPT_VERSION, "usage": {"total_tokens": 42},
        "latencyMs": task["result"]["plainSummary"]["metadata"]["latencyMs"], "droppedAnchorsCount": 1,
    }
    summary, = client.get(project_url + "/analyses").json()
    assert task == summary | {"result": task["result"], "reviews": [], "raw_log": inputs["raw_log"]}
    login(client, "review")
    assert client.post(route + "/reviews", json=REVIEW).status_code == 201
    frozen = client.get(route).json()
    login(client)
    denied = client.post(route + "/explain")
    assert denied.status_code == 409
    assert denied.json()["detail"] == "该报告已有审核记录且已冻结，请点击「重新分析（新任务）」生成新报告后再解读。"
    model.assert_called_once()

    git.git(repository[0], "commit", "--allow-empty", "-qm", "Move HEAD")
    response = client.post(route + "/retry")
    assert response.status_code == 201
    child = response.json()
    assert child["id"] != task["id"] and child["parent_task_id"] == task["id"]
    assert child["reviews"] == [] and child["review_count"] == 0
    assert child["head_sha"] != task["head_sha"] and child["base_sha"] == task["head_sha"]
    assert {k: child[k] for k in inputs} == inputs
    assert client.get(route).json() == frozen


def test_pull_request_llm_and_retry_overrides(client, project_url, repository, model):
    route, task = analyze(client, project_url, task_type="pull_request", base_ref="HEAD~1",
                          head_ref="HEAD", use_llm=True)
    assert task["llm_status"] == "generated" and task["base_tip_sha"] == repository[1]
    assert task["llm_meta"]["model"] == "mock"
    again = client.post(route + "/retry", json={}).json()
    assert again["parent_task_id"] == task["id"] and again["task_type"] == "pull_request"
    assert again["llm_status"] == "generated" and model.call_count == 2
    disabled = client.post(route + "/retry", json={"use_llm": False}).json()
    assert disabled["llm_status"] == "not_requested" and model.call_count == 2


def test_static_failure_saved_after_ref_validation_and_retried(client, project_url, repository, model):
    url = project_url + "/analyses"
    with patch.object(repo_analyzer, "analyze_change") as analyze_change:
        for invalid in ({"title": "  "}, {"base_ref": "missing"}, {"head_ref": "bad ref"},
                        {"raw_log_source": "a" * 201}, {"missing_stages": "a" * 2001}):
            assert client.post(url, json={"title": "校验", **invalid}).status_code == 422
        analyze_change.assert_not_called()
        for exc in (git.RepositoryError("无法读取"), HTTPException(422, "参数无效")):
            analyze_change.side_effect = exc
            assert client.post(url, json={"title": "校验"}).status_code == 422
        assert client.get(url).json() == []
        error = "静态分析异常" + "!" * 1000
        analyze_change.side_effect = RuntimeError(error)
        route, failed = analyze(client, project_url, use_llm=True)
    assert failed["status"] == "failed" and failed["error_message"] == error[:1000]
    assert (failed["base_sha"], failed["head_sha"]) == repository[1:]
    assert failed["llm_status"] == "not_requested" and failed["llm_meta"] == {}
    assert failed["diagnostics"].keys() == DIAGNOSTICS and failed["existingTests"] == []
    assert client.post(route + "/explain").status_code == 409
    model.assert_not_called()
    login(client, "review")
    denied = client.post(route + "/reviews", json=REVIEW)
    assert denied.status_code == 400
    assert denied.json()["detail"] == "分析失败的任务不能提交审核结论，请先重新分析。"
    login(client)
    child = client.post(route + "/retry", json={"use_llm": True})
    assert child.status_code == 201
    assert child.json()["parent_task_id"] == failed["id"] and child.json()["status"] == "completed"
    assert child.json()["llm_status"] == "generated" and child.json()["error_message"] == ""
    assert client.get(route).json() == failed


def test_explain_only_updates_llm_and_persists_failure_and_recovery(client, project_url, model, monkeypatch):
    route, task = analyze(client, project_url, user_prompt="说明修改")
    result = task["result"]
    assert result["fileChanges"] and result["flowComparisons"]
    successful_call = model.side_effect
    model.side_effect = llm_service.LLMError("模拟超时")
    with monkeypatch.context() as scoped:
        scoped.setattr(repo_analyzer, "analyze_change", lambda *a, **k: pytest.fail("解读不可重跑静态分析"))
        response = client.post(route + "/explain")
        assert response.status_code == 200
        failed = response.json()
        assert failed["llm_status"] == failed["result"]["llmStatus"] == "failed"
        assert failed["status"] == failed["result"]["status"] == "partial"
        assert failed["llm_meta"] == {"model": "mock", "llmError": "模拟超时"}
        assert failed["result"]["plainSummary"] == result["plainSummary"] | {"llmError": "模拟超时"}
        assert client.get(route).json() == failed
        model.assert_called_once()

        model.side_effect = successful_call
        response = client.post(route + "/explain")
        assert response.status_code == 200
        recovered = response.json()
        assert recovered["status"] == recovered["result"]["status"] == "completed"
        assert recovered["llm_status"] == recovered["result"]["llmStatus"] == "generated"
        summary = recovered["result"]["plainSummary"]
        assert "llmError" not in summary and "llmError" not in recovered["llm_meta"]
        assert recovered["llm_meta"] == {"model": "mock", **summary["metadata"]}
        assert [a["path"] for a in summary["anchors"]] == ["sample.py"]
        pack = json.loads(model.call_args.args[2])
        assert pack["userPrompt"] == "说明修改"
        assert pack["changedFiles"][0]["diff"] == result["fileChanges"][0]["diff"]
        assert pack["existingTests"] == result["existingTests"]
        assert client.get(route).json() == recovered and model.call_count == 2
        assert client.get(route + "/checks").json()["suggestedTests"] == ["验证返回值"]
        for detail in (failed, recovered):
            for key in result.keys() - {"plainSummary", "status", "llmStatus"}:
                assert detail["result"][key] == result[key]

    model.side_effect = RuntimeError("模拟服务异常")
    partial = client.post(route + "/explain").json()
    assert partial["llm_meta"]["llmError"] == "模拟服务异常"
    assert client.get(route).json() == partial
    model.side_effect = successful_call
    child = client.post(route + "/retry").json()
    assert child["parent_task_id"] == task["id"] and child["llm_status"] == "generated"
    assert client.get(route).json() == partial


def test_review_during_model_call_also_freezes_snapshot(client, app, project_url, model):
    route, task = analyze(client, project_url)

    def review_before_response(*args, **kwargs):
        with app.state.sessions() as db:
            db.add(ReviewRecord(task_id=task["id"], author_id=2, created_at=1, **REVIEW))
            db.commit()
        return json.dumps({"headline": "不应保存"})

    model.side_effect = review_before_response
    assert client.post(route + "/explain").status_code == 409
    frozen = client.get(route).json()
    assert frozen["review_count"] == 1 and frozen["result"] == task["result"]
    assert frozen["llm_status"] == "not_requested"


def test_reviewer_can_edit_project_notes_but_viewer_cannot(client, project_url):
    url = project_url + "/notes"
    note = {"title": "原文", "content": "待确认", "target_type": "line", "target_label": "函数",
            "target_key": "sample.py::2", "file_path": "sample.py", "line_number": 2}
    login(client, "review")
    saved = client.post(url, json=note).json()
    path = f"{url}/{saved['id']}"
    assert client.patch(path, json={"content": " "}).status_code == 422
    edits = {"title": "核对返回值", "content": "检查边界", "kind": "issue"}
    assert client.patch(path, json=edits).json() == saved | edits
    login(client)
    assert client.put(project_url + "/members", json={"user_id": 2, "access_level": "viewer"}).status_code == 200
    login(client, "review")
    assert client.get(url).json() == [saved | edits]
    assert client.patch(path, json={"title": "替换"}).status_code == 403
    assert client.delete(path).status_code == 403


def test_developer_reviewer_and_viewer_permissions(client, project_url, model):
    url = project_url
    route, task = analyze(client, url)
    denied = client.post(route + "/reviews", json=REVIEW)
    assert denied.status_code == 403 and "开发者" in denied.json()["detail"]
    assert client.post(route + "/explain").json()["llm_status"] == "generated"
    assert client.post(route + "/retry", json={"use_llm": False}).status_code == 201
    assert client.post(url + "/coverage", json=COVERAGE).status_code == 201
    assert client.post(url + "/overview/generate", json={"use_llm": False}).status_code == 200
    assert client.put(url + "/members", json={"user_id": 1, "access_level": "viewer"}).status_code == 400
    for uid, level in ((2, "maintainer"), (3, "viewer")):
        assert client.put(url + "/members", json={"user_id": uid, "access_level": level}).status_code == 200

    for username in ("review", "other"):
        login(client, username)
        assert client.get(route + "/checks").json()["task_id"] == task["id"]
        assert client.get(url + "/coverage").json()[0].keys() == REPORT_FIELDS
        assert client.get(route + "/export").status_code == 200
        for endpoint, payload in (
            (url + "/analyses", {"title": "拒绝写入"}), (route + "/retry", {}), (route + "/explain", {}),
            (url + "/overview/generate", {"use_llm": False}), (url + "/coverage", COVERAGE),
            (url + "/git/branches", {"name": "blocked"}), (url + "/git/fetch", {}),
            (url + "/git/stage", {"all": True}), (url + "/git/unstage", {"all": True}),
            (url + "/git/commit", {"message": "blocked"}),
        ):
            assert client.post(endpoint, json=payload).status_code == 403, endpoint
        assert client.patch(url, json={"name": "blocked"}).status_code == 403
        assert client.put(url + "/members", json={"user_id": 3, "access_level": "maintainer"}).status_code == 403
        assert client.delete(url + "/members/3").status_code == 403
    assert client.post(url + "/notes", json={
        "title": "禁止写入", "content": "禁止写入", "target_label": "文件", "target_key": "sample.py",
    }).status_code == 403
    assert client.post(route + "/reviews", json=REVIEW).status_code == 403
    model.assert_called_once()

    login(client, "review")
    for status in ("not_run", "passed", "failed", "blocked"):
        payload = {"verdict": "approved", "comment": "已检查", "test_status": status}
        for notes in ({}, {"test_notes": "  "}):
            assert client.post(route + "/reviews", json=payload | notes).status_code == 422
    assert client.post(route + "/reviews", json=REVIEW).status_code == 201


def test_server_owner_and_maintainer_can_edit_and_clear_reviewer(server_settings, repository, monkeypatch):
    _, app = server_settings
    with create_client(app) as client:
        login(client, "admin")
        # Exercise the non-SQLite registration path against the test DB, with raw driver SQL disabled.
        with monkeypatch.context() as scoped:
            scoped.setattr(app.state.sessions.kw["bind"].dialect, "name", "postgresql")
            scoped.setattr("sqlalchemy.engine.Connection.exec_driver_sql",
                           lambda *a, **k: pytest.fail("unexpected SQLite statement"))
            assigned = client.post("/api/projects", json={
                "name": "Server", "repository_path": str(repository[0]), "owner_id": 1, "reviewer_id": 2,
            })
            assert assigned.status_code == 201, assigned.text
        route = f"/api/projects/{assigned.json()['id']}"
        login(client, "dev")
        edited = client.patch(route, json={"reviewer_id": None})
        assert edited.status_code == 200
        assert edited.json()["reviewer_id"] is None and edited.json()["name"] == "Server"
        assert [row["id"] for row in client.get(route + "/members").json()] == [1]
        login(client, "review")
        assert client.get(route).status_code == 404
        for level in ("viewer", "collaborator", "maintainer"):
            login(client, "dev")
            assert client.put(route + "/members", json={"user_id": 3, "access_level": level}).status_code == 200
            login(client, "other")
            response = client.patch(route, json={"name": "Renamed", "description": "多人项目", "reviewer_id": 4})
            if level != "maintainer":
                assert response.status_code == 403
            else:
                assert response.status_code == 200 and response.json()["reviewer_id"] == 4


def test_admin_password_reset_revokes_all_old_sessions(client, app, admin):
    login(client, admin)
    with TestClient(app, headers={"X-Requested-With": "ImpactTrace"}) as first, \
            TestClient(app, headers={"X-Requested-With": "ImpactTrace"}) as second:
        for browser in (first, second):
            login(browser)
        assert client.patch("/api/admin/users/1", json={"password": "replacement-password"}).status_code == 200
        assert client.get("/api/auth/me").status_code == 200
        for browser in (first, second):
            assert browser.get("/api/auth/me").status_code == 401
        with app.state.sessions() as db:
            assert db.scalar(select(LoginSession).where(LoginSession.user_id == 1)) is None
        assert first.post("/api/auth/login", json={"username": "dev", "password": "replacement-password"}).status_code == 200


def test_chat_history_is_filtered_by_resolved_revision_before_limiting(client, app, project_url, repository, monkeypatch):
    _, base, head = repository
    calls = []

    def answer(path, name, question, *, revision, history, **kwargs):
        calls.append((revision, [message["content"] for message in history]))
        return {"answer": f"答{question}"}

    monkeypatch.setattr(repo_analyzer, "ask_repository", answer)
    url = project_url + "/chats/messages"
    thread_id = None
    for revision, question, expected in (
        ("HEAD~1", "A1", base), ("HEAD", "B1", head), ("HEAD", "B2", head), ("HEAD", "B3", head),
        (base[:12], "A2", base), ("WORKTREE", "W1", "WORKTREE"), (head, "B4", head), ("HEAD", "B5", head),
    ):
        response = client.post(url, json={"thread_id": thread_id, "revision": revision, "question": question})
        assert response.status_code == 200, response.text
        turn = response.json()
        thread_id = turn["thread"]["id"]
        assert turn["user_message"]["meta"]["revision"] == turn["assistant_message"]["meta"]["revision"] == expected
    assert calls[:2] == [(base, []), (head, [])]
    assert calls[4:6] == [(base, ["A1", "答A1"]), ("WORKTREE", [])]
    assert calls[-1] == (head, ["B2", "答B2", "B3", "答B3", "B4", "答B4"])
    with app.state.sessions() as db:
        rows = list(db.scalars(select(ChatMessage).order_by(ChatMessage.id)))
        assert [json.loads(m.meta_json)["revision"] for m in rows] == [rev for rev, _ in calls for _ in range(2)]
        rows[0].meta_json = "{}"
        db.commit()
    client.post(url, json={"thread_id": thread_id, "revision": "WORKTREE", "question": "W2"}).raise_for_status()
    assert calls[-1] == ("WORKTREE", ["A1", "W1", "答W1"])
