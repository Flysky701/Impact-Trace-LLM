import json

import pytest

from app.coverage_service import (
    evaluate_task_coverage,
    extract_changed_head_lines,
    parse_coverage_payload,
)


def test_cobertura_combines_classes_and_strips_longest_source():
    xml = r"""
    <coverage line-rate="0.667" branch-rate="0.75" lines-covered="2" lines-valid="3"
              branches-covered="3" branches-valid="4">
      <sources><source>C:\work</source><source>C:\work\repo\</source></sources>
      <packages><package><classes>
        <class filename="c:\work\repo\tinydb\table.py">
          <methods><method><lines><line number="90" hits="1"/></lines></method></methods>
          <lines>
            <line number="4" hits="0"/>
            <line number="1" hits="4" branch="true" condition-coverage="50% (1/2)"/>
          </lines>
        </class>
        <class filename="./tinydb//table.py"><lines>
          <line number="4" hits="2" branch="true" condition-coverage="100% (2/2)"/>
          <line number="7" hits="0"/><line number="7" hits="0"/>
        </lines></class>
      </classes></package></packages>
    </coverage>"""
    assert parse_coverage_payload(xml) == {
        "format": "cobertura_xml", "line_rate": 66.67, "branch_rate": 75.0,
        "lines_covered": 2, "lines_valid": 3, "branches_covered": 3, "branches_valid": 4,
        "file_count": 1, "files": {
            "tinydb/table.py": {"covered": [1, 4], "missed": [7], "branch_covered": 3, "branch_valid": 4},
        },
    }


def test_xml_file_counts_and_empty_report():
    data = parse_coverage_payload("""
        <coverage xmlns="urn:cov" line-rate="0.5">
          <sources><source>/home/my/project</source></sources>
          <class filename="/home/my/project/sub/a"><lines>
            <line number="1" hits="0"/><line number="2" hits="1"/>
          </lines></class>
        </coverage>""", "cobertura_xml")
    assert data["files"]["sub/a"]["covered"] == [2]
    assert data["line_rate"] == 50.0
    assert data["branch_rate"] is None
    empty = parse_coverage_payload('<coverage line-rate="0" branch-rate="0"/>')
    assert empty["line_rate"] is empty["branch_rate"] is None
    assert empty["file_count"] == 0


def test_jacoco_uses_source_lines_and_report_counters_only():
    data = parse_coverage_payload("""
        <report name="example"><group name="main"><package name="com/example">
          <class name="com/example/A"/>
          <sourcefile name="A.kt">
            <line nr="3" mi="3" ci="0" mb="2" cb="0"/>
            <line nr="5" mi="1" ci="2" mb="1" cb="1"/>
            <line nr="6" mi="0" ci="0"/>
            <counter type="LINE" missed="1" covered="1"/>
          </sourcefile>
        </package></group>
        <counter type="LINE" missed="1" covered="4"/>
        <counter type="BRANCH" missed="3" covered="2"/>
        <counter type="METHOD" missed="1" covered="1"/>
        </report>""")
    assert data["files"] == {
        "com/example/A.kt": {"covered": [5], "missed": [3], "branch_covered": 1, "branch_valid": 4},
    }
    assert data["format"] == "cobertura_xml"
    assert (data["lines_covered"], data["lines_valid"], data["line_rate"]) == (4, 5, 80.0)
    assert (data["branches_covered"], data["branches_valid"], data["branch_rate"]) == (2, 5, 40.0)


def test_coverage_py_json_with_summary_arcs_and_totals():
    payload = {
        "meta": {"branch_coverage": True},
        "files": {
            "./tinydb/table.py": {
                "executed_lines": [3, 1, 3], "missing_lines": [2, 3, 5],
                "summary": {"covered_branches": 2, "num_branches": 3},
            },
            "tinydb/query.py": {
                "executed_lines": [1, 2], "missing_lines": [],
                "executed_branches": [[2, -1]], "missing_branches": [[2, 4], [4, -1]],
            },
        },
        "totals": {"covered_lines": 4, "num_statements": 6, "covered_branches": 3, "num_branches": 6},
    }
    result = parse_coverage_payload("\ufeff" + json.dumps(payload), "coverage_json")
    assert result["files"]["tinydb/table.py"] == {
        "covered": [1, 3], "missed": [2, 5], "branch_covered": 2, "branch_valid": 3,
    }
    assert result["files"]["tinydb/query.py"]["branch_covered"] == 1
    assert result["files"]["tinydb/query.py"]["branch_valid"] == 3
    assert result["line_rate"] == 66.67
    assert result["branch_rate"] == 50


@pytest.mark.parametrize("wrapped", [False, True])
def test_istanbul_statements_line_map_and_absolute_roots(wrapped):
    entries = {
        r"C:\work\repo\src\main.ts": {
            "statementMap": {"0": {"start": {"line": 3}, "end": {"line": 6}},
                             "1": {"start": {"line": 3}}, "2": {"start": {"line": 8}}},
            "s": {"0": 0, "1": 4, "2": 0}, "b": {"0": [0, 1], "1": [0, 4, 2]},
        },
        "/workspace/repo/pkg/index.js": {"l": {"7": 0, "1": 1}, "b": {}},
    }
    result = parse_coverage_payload(json.dumps({"files": entries} if wrapped else entries))
    assert result["format"] == "coverage_json"
    assert result["files"] == {
        "src/main.ts": {"covered": [3], "missed": [8], "branch_covered": 3, "branch_valid": 5},
        "pkg/index.js": {"covered": [1], "missed": [7], "branch_covered": 0, "branch_valid": 0},
    }
    assert (result["line_rate"], result["branch_rate"]) == (50, 60)


def test_custom_json_absolute_and_relative_paths_merge_with_both_branch_spellings():
    result = parse_coverage_payload(json.dumps({"files": {
        "/workspace/shop/pkg/a.py": {"covered": [3, 4], "missed": [2, 5], "branches_covered": 1,
                                     "branches_valid": 3},
        r".\pkg\a.py": {"covered": [2, 4], "missed": [3], "branch_covered": 2, "branch_valid": 2},
        "pkg/b.py": {"covered": [], "missed": []},
    }}))
    assert result["file_count"] == 2
    assert result["files"]["pkg/a.py"] == {
        "covered": [2, 3, 4], "missed": [5], "branch_covered": 3, "branch_valid": 5,
    }
    assert (result["line_rate"], result["branch_rate"]) == (75, 60)


def test_infers_common_checkout_path_for_absolute_files_only():
    result = parse_coverage_payload(json.dumps({"files": {
        "/build/ci/my-project/pkg/x.py": {"covered": [1]},
        "/build/ci/my-project/utils/y.py": {"covered": [2]},
        "/build/ci/my-project/main.py": {"covered": [3]},
        "D:/build/ci/my-project/lib/other.py": {"covered": [4]},
        "pkg/z.py": {"covered": []},
    }}))
    assert set(result["files"]) == {"pkg/x.py", "utils/y.py", "pkg/z.py", "main.py", "lib/other.py"}
    assert result["branch_rate"] is None


@pytest.mark.parametrize("declaration", [
    '<!DOCTYPE coverage SYSTEM "file:///tmp/example">',
    '<!DoCtYpE coverage [<!ENTITY x "sample">]>',
    '<!enTITY x SYSTEM "file:///etc/example">',
])
def test_forbids_xml_declarations_before_parsing(declaration):
    with pytest.raises(ValueError, match="DOCTYPE|ENTITY"):
        parse_coverage_payload(declaration + "<coverage/>")


@pytest.mark.parametrize("content,fmt", [
    (None, "auto"), (b"str", "auto"), (" \t\n", "auto"), ("{}", "lcov"), ("{}", None),
    ("<coverage>", "auto"), ("<not-coverage/>", "auto"), ("<coverage/>", "coverage_json"),
    ('<coverage line-rate="2"/>', "auto"),
    ('<coverage><class filename="x"><lines><line number="0" hits="1"/></lines></class></coverage>', "auto"),
    ('<coverage><class filename="x"><lines><line number="2" hits="?"/></lines></class></coverage>', "auto"),
    ('<class filename="x"><lines><line number="3" hits="1" condition-coverage="bad"/></lines></class>', "auto"),
    ("{broken", "auto"), ("[]", "auto"), ("null", "auto"), ("{}", "auto"),
    ('{"files":[]}', "auto"), ('{"files":{}}', "auto"), ('{"unknown":{"covered":[1]}}', "auto"),
    ('{"files":{"":{"covered":[]}}}', "auto"), ('{"files":{"../outside":{"covered":[]}}}', "auto"),
])
def test_bad_payloads_are_value_errors(content, fmt):
    with pytest.raises(ValueError):
        parse_coverage_payload(content, fmt)


@pytest.mark.parametrize("record", [
    None, {}, {"unrelated": 3}, {"covered": True}, {"missed": [0]}, {"covered": [True]},
    {"executed_lines": [1.0]}, {"missing_lines": ["2"]}, {"executed_lines": [-1]},
    {"covered": [1], "branch_valid": True}, {"covered": [], "branches_covered": 3, "branches_valid": 2},
    {"executed_lines": [], "summary": {"num_branches": 2, "covered_branches": False}},
    {"executed_lines": [], "executed_branches": [[1, False]]},
    {"statementMap": {"0": {"start": {"line": True}}}, "s": {"0": 1}},
    {"statementMap": {}, "s": {"0": 1}}, {"statementMap": {"0": {}}, "s": {"0": 1}},
    {"l": {"0": 1}}, {"l": {"2": False}}, {"l": {"2": 1}, "b": {"0": [0, -1]}},
])
def test_bad_file_entries(record):
    with pytest.raises(ValueError):
        parse_coverage_payload(json.dumps({"files": {"x.py": record}}))


def test_diff_tracks_both_hunk_counts_and_handles_header_like_source():
    changes = [
        {"path": r".\app\a.py", "status": "modified", "diff": (
            "diff --git a/app/a.py b/app/a.py\n--- a/app/a.py\n+++ b/app/a.py\n"
            "@@ -1,4 +1,5 @@ def f():\n context\n---old\n+++new\n+added\n keep\n tail\n"
            "--- a/not-a-hunk\n+++ b/not-a-hunk\n"
            "@@ -10 +11 @@\n-old\n\\ No newline at end of file\n+new\n"
            "@@ -13,2 +13,0 @@\n-gone\n-gone\n"
            "@@ -15,0 +15,2 @@\n+one\n+two\n"
        )},
        {"path": "app//a.py", "after": [[3, 3], [1, 1]]},
        {"path": "new.py", "status": "added", "diff": "@@ -0,0 +1,2 @@\r\n+\r\n+x\r\n"},
        {"path": "pure.py", "diff": "@@ -2,2 +2 @@\n-old\n kept", "after": [[2, 2]]},
        {"path": "deleted.py", "status": "deleted", "after": [[1, 2]]},
        {"path": "asset", "binary": True, "after": [[1, 1]]},
        {"path": "git.bin", "diff": "GIT binary patch\n@@ -1 +1 @@\n+x"},
        {"path": "file.bin", "diff": "Binary files a/foo and b/foo differ\n@@ -1 +1 @@\n+x"},
        {"path": "./fallback", "diff": "", "after": [[20, 20], [10, 12], [12, 12], [0, 1], [2], [True, 3]]},
    ]
    assert extract_changed_head_lines(changes) == {
        "app/a.py": [1, 2, 3, 11, 15, 16], "new.py": [1, 2], "fallback": [10, 11, 12, 20],
    }


def test_explicit_head_lines_override_previews_and_legacy_truncation_uses_complete_counts():
    preview = "@@ -0,0 +1,4 @@\n+one"
    assert extract_changed_head_lines([
        {"path": "new.py", "diff": preview, "changedHeadLines": [4, 2, 4, True, -1, 0, 3.5, "3"]},
        {"path": "empty.py", "diff": preview, "changedHeadLines": [], "after": [[1, 4]]},
        {"path": "pr.py", "status": "added", "diffTruncated": True, "diff": preview, "additions": 4},
        {"path": "new_without_count.py", "status": "added", "diffTruncated": True,
         "diff": preview, "after": [[1, 4]]},
        {"path": "old.py", "diff": preview + "\n... 其余 3 行差异已折叠，可点击源码锚点查看全文 ...",
         "after": [[1, 4]]},
    ]) == {"new.py": [2, 4], "pr.py": [1, 2, 3, 4], "new_without_count.py": [1, 2, 3, 4],
           "old.py": [1, 2, 3, 4]}


SHA = "abcde1234567890" + "f" * 25
CHANGES = [{"path": "backend/app/main.py", "after": [[2, 5]]}]


def report(revision=SHA, *, created=1, number=1):
    return {
        "id": number, "project_id": 1, "revision": revision, "source_name": "CI",
        "format": "coverage_json", "scope": "backend", "collected_at": 1,
        "line_rate": 66.67, "branch_rate": 25.0, "lines_covered": 2, "lines_valid": 3,
        "branches_covered": 1, "branches_valid": 4, "file_count": 1, "created_at": created,
        "files": {"app/main.py": {"covered": [1, 2], "missed": [4]}},
    }


@pytest.mark.parametrize("head,revisions,status", [
    (SHA, [], "not_imported"), (SHA, ["xxx", "WORKTREE", ""], "revision_mismatch"),
    ("", [SHA], "revision_mismatch"),
    (SHA, [SHA[:6]], "revision_mismatch"), ("nonhex_1234", ["nonhex_"], "revision_mismatch"),
])
def test_unavailable_coverage_is_not_zero(head, revisions, status):
    reports = [report(rev, number=i) for i, rev in enumerate(revisions, 1)]
    result = evaluate_task_coverage(head, CHANGES, reports)
    assert result["status"] == status
    assert result["reason"] and result["statusLabel"]
    assert result["overallLineRate"] is result["overallBranchRate"] is result["changedLineRate"] is None
    assert result["changedCoveredCount"] == result["changedExecutableCount"] == 0
    assert result["missingFiles"] == result["uncoveredFiles"] == []
    if reports:
        assert result["report"] == {k: v for k, v in reports[-1].items() if k != "files"}
    else:
        assert result["report"] is None


@pytest.mark.parametrize("head,reports", [("WORKTREE", []), ("  workTree ", [report()])])
def test_worktree_never_binds_a_report(head, reports):
    result = evaluate_task_coverage(head, CHANGES, reports)
    assert result["status"] == "not_applicable"
    assert result["reason"] == "工作区预审无固定提交 SHA，不绑定覆盖率报告。"
    assert result["report"] is result["overallLineRate"] is result["changedLineRate"] is None


@pytest.mark.parametrize("head,revision", [(SHA, SHA.upper()), (SHA[:7], SHA), (SHA, SHA[:8].upper())])
def test_latest_matching_report_and_changed_executable_lines(head, revision):
    latest = report(revision, created=5, number=2)
    latest["files"] = json.dumps({r"\repo\backend\app\main.py": {"covered": [1, 2], "missed": [4]}})
    reports = [report("deadbee", created=9), report(created=5), latest, report(created=4, number=3)]
    result = evaluate_task_coverage(head, CHANGES, reports)
    assert result["status"] == "matched"
    assert result["report"]["id"] == 2 and "files" not in result["report"]
    assert (result["overallLineRate"], result["overallBranchRate"]) == (66.67, 25.0)
    assert (result["changedCoveredCount"], result["changedExecutableCount"], result["changedLineRate"]) == (1, 2, 50)
    assert result["uncoveredFiles"] == [{
        "path": "backend/app/main.py", "changedExecutableLines": [2, 4], "coveredChangedLines": [2],
        "uncoveredChangedLines": [4], "changedLineRate": 50,
    }]
    assert not result["missingFiles"]


def test_not_applicable_with_only_non_executable_or_non_production_changes():
    paths = ["README.md", "settings.yml", "tests/helper.py", "test_login.py", "foo_test.go",
             "app/src/androidTest/Case.kt", "ExampleTest.java", "web/app.spec.ts", "vite.config.js"]
    changes = [{"path": path, "after": [[1, 2]]} for path in paths]
    changes += [{"path": "app/main.py", "diff": "@@ -2,0 +3 @@\n+# comment"},
                {"path": "old.py", "diff": "@@ -1 +0,0 @@\n-removed"}]
    result = evaluate_task_coverage(SHA, changes, [report()])
    assert result["status"] == "not_applicable" and result["missingFiles"] == []
    assert result["changedExecutableCount"] == 0 and result["changedLineRate"] is None
    assert (result["overallLineRate"], result["overallBranchRate"]) == (66.67, 25)
    assert "files" not in result["report"]


def test_partial_keeps_matched_metrics_and_sorts_uncovered_and_missing_files():
    item = report()
    item["files"].update({
        "z.py": {"covered": [], "missed": [3, 2]}, "a.py": {"covered": [], "missed": [4]},
        "ok.py": {"covered": [1], "missed": []}, "nested/ok.py": {"covered": [], "missed": [1]},
    })
    changes = CHANGES + [{"path": path, "after": [[1, 5]]}
                         for path in ("z.py", "not_in.kt", "a.py", "ok.py", "missing.ts")]
    result = evaluate_task_coverage(SHA, changes, [item])
    assert result["status"] == "partial" and "不完整" in result["reason"]
    assert result["missingFiles"] == ["missing.ts", "not_in.kt"]
    assert (result["changedCoveredCount"], result["changedExecutableCount"], result["changedLineRate"]) == (2, 6, 33.33)
    assert [f["path"] for f in result["uncoveredFiles"]] == ["z.py", "a.py", "backend/app/main.py"]
    assert result["uncoveredFiles"][0]["uncoveredChangedLines"] == [2, 3]
    assert result["uncoveredFiles"][0]["changedLineRate"] == 0.0


def test_ambiguous_or_non_segment_suffix_is_missing():
    item = report()
    item["files"] = {key: {"covered": [1], "missed": []}
                     for key in ("first/app.py", "second/app.py", "somefile.py")}
    changes = [{"path": key, "after": [[1, 1]]} for key in ("app.py", "file.py")]
    result = evaluate_task_coverage(SHA, changes, [item])
    assert result["status"] == "partial"
    assert result["missingFiles"] == ["app.py", "file.py"]
    assert result["changedLineRate"] is None
    assert result["changedExecutableCount"] == result["changedCoveredCount"] == 0
