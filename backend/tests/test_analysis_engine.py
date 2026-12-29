"""End-to-end analysis of disposable local repositories. Model responses are offline."""
import json
from unittest.mock import patch

import httpx
import pytest

from app import git_service as git, llm_service, python_graph, repo_analyzer, topology_builder


def write(repo, files):
    for path, source in files.items():
        file = repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        if source is None:
            file.unlink()
        else:
            file.write_bytes(source.encode())


def compare(repo, before, after, *, committed=False, **kwargs):
    git.git(repo, "init", "-q")
    git.git(repo, "config", "core.autocrlf", "false")

    def save(message):
        git.git(repo, "add", "-A")
        return git.create_commit(repo, message, identity=("Local", "tests@example.invalid"))["sha"]

    write(repo, before)
    base = save("base")
    write(repo, after)
    head = save("head") if committed else "WORKTREE"
    return repo_analyzer.analyze_change(repo, "Example", base, head, **kwargs)


def test_also_changed_and_shortest_call_chain(tmp_path):
    before = """class Table:
    def update(self, value):
        return value
    def upsert(self, value):
        return self.update(value)
    def save(self, value):
        return self.upsert(value)
"""
    after = before.replace("return value", "return value + 1").replace("self.update(value)", "self.update(value or 0)")
    report = compare(tmp_path, {"table.py": before}, {"table.py": after}, committed=True)
    first, second = report["impactRadius"]
    assert first["chain"] == "Table.update → Table.upsert"
    assert first["alsoChanged"] is True and first["distance"] == 1
    assert second["chain"] == "Table.upsert → Table.save"
    assert second["alsoChanged"] is False and second["distance"] == 1
    assert first["revision"] == first["anchor"]["revision"] == "head"
    assert report["diagnostics"]["impactCount"] == 2


def test_cycles_and_self_calls_are_finite_and_unique(tmp_path):
    before = """def a(): return a() + b() + c()
def b(): return a()
def c(): return b()
def d(): return a() + b()
def alone(): return alone()
"""
    after = before.replace("return a()", "return 1 + a()").replace("return alone()", "return 1 + alone()")
    result = compare(tmp_path, {"cycle.py": before}, {"cycle.py": after})
    impacts = result["impactRadius"]
    assert len(impacts) == 4
    assert {i["chain"] for i in impacts} == {"a → b", "b → a", "b → c", "a → d"}
    assert all(i["distance"] == 1 for i in impacts)
    assert result["diagnostics"]["truncated"] is False


@pytest.mark.parametrize("depth,width,reason", [(4, 0, "深度"), (1, 25, "数量"), (3, 22, "")])
def test_impact_limits_report_only_actual_truncation(tmp_path, depth, width, reason):
    source = "def f0(): return 0\n"
    source += "".join(f"def f{i}(): return f{i-1}()\n" for i in range(1, depth + 1))
    source += "".join(f"def w{i}(): return f0()\n" for i in range(width))
    result = compare(tmp_path, {"a.py": source}, {"a.py": source.replace("return 0", "return 1")})
    diag = result["diagnostics"]
    assert diag["truncated"] is bool(reason)
    assert (reason in diag["truncationReason"]) if reason else (diag["truncationReason"] == "")
    assert result["status"] == ("partial" if reason else "completed")
    assert diag["impactCount"] == min(min(depth, 3) + width, 25)


def test_snapshot_isolation_for_modified_deleted_and_added_symbols(tmp_path):
    before = {
        "core.py": "def root(): return 0\ndef other(): return 2\ndef removed(): return 3\n",
        "mid.py": "from core import root as dep\ndef mid(): return dep()\n",
        "up.py": "from core import other as dep\ndef ghost(): return dep()\n",
        "callers.py": "def old(): return removed()\ndef new(): return added()\n",
    }
    after = {
        "core.py": "def root(): return 1\ndef other(): return 2\ndef added(): return 4\n",
        "mid.py": "from core import other as dep\n\n\ndef mid(): return dep()\n",
        "up.py": "from mid import mid as dep\ndef ghost(): return dep()\n",
        "callers.py": "\n\n" + before["callers.py"],
    }
    report = compare(tmp_path, before, after, committed=True)
    # root → mid exists only in base. mid → ghost exists only in head.
    assert {(i["chain"], i["revision"], i["anchor"]["line"]) for i in report["impactRadius"]} == {
        ("root → mid", "base", 2), ("removed → old", "base", 1), ("added → new", "head", 4),
    }
    for item in report["impactRadius"]:
        assert item["revision"] == item["anchor"]["revision"]
    for item in report["flowComparisons"]:
        graph = item["flowGraph"]
        assert graph["base"]["sha"] == report["baseSha"] and graph["head"]["sha"] == report["headSha"]
        if item["status"] in ("added", "deleted"):
            empty, full = ("base", "head") if item["status"] == "added" else ("head", "base")
            assert graph[empty]["nodes"] == graph[empty]["edges"] == []
            assert {n["status"] for n in graph[full]["nodes"] + graph[full]["edges"]} == {item["status"]}
            assert graph["hasEdgeChanges"]


def test_decorators_and_nested_scope_boundaries(tmp_path):
    source = """class Worker:
    @first
    @guard(mode=1)
    async def run(self):
        def inner():
            if hidden():
                save()
        class Nested:
            def work(self):
                bad()
        async def deferred():
            await later()
        visible()
"""
    parsed = python_graph.parse_python("worker.py", source, "worker")
    symbol = next(s for s in parsed["symbols"] if s["kind"] == "function")
    assert symbol["line"] == 2 and symbol["branches"] == 0
    assert [c["name"] for c in symbol["calls"]] == ["visible"]
    result = compare(tmp_path, {"worker.py": source}, {"worker.py": source.replace("@first", "@second")})
    flow, = result["flowComparisons"]
    assert flow["symbolName"] == "Worker.run" and flow["status"] == "modified"
    graph = flow["flowGraph"]["head"]
    assert graph["nodes"][0]["status"] == "modified"
    assert len(graph["collapsedComplexSyntax"]) == 3
    assert [n["label"] for n in graph["nodes"] if n["kind"] == "call"] == ["visible()"]


def test_large_files_and_limit_skip_only_affected_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(python_graph, "MAX_PYTHON_FILES", 4)
    large = "#" * (2 * 1024 * 1024 + 1)
    result = compare(tmp_path, {
        "a.py": "def run(): return 1\n", "b.py": large, "c.py": "def c(): return 1\n",
        "d.py": large, "e.py": "pass\n",
    }, {"a.py": "def run(): return 2\n", "b.py": "pass\n", "c.py": large})
    skipped = {s["path"]: s["reason"] for s in result["diagnostics"]["skippedFiles"]}
    assert list(skipped) == ["b.py", "c.py", "d.py", "e.py"]
    assert all("2 MiB" in skipped[p] for p in ("b.py", "c.py", "d.py"))
    assert "数量" in skipped["e.py"]
    assert [c["path"] for c in result["fileChanges"]] == ["a.py"]
    assert [c["symbolName"] for c in result["flowComparisons"]] == ["run"]
    assert result["status"] == "partial"


def test_unresolved_calls_keep_deleted_locations_and_prefer_shared_head_locations(tmp_path):
    source = "def run():\n    external()\n"
    result = compare(tmp_path, {"old.py": source, "shared.py": source},
                     {"old.py": None, "new.py": source}, committed=True)
    diag = result["diagnostics"]
    assert diag["unresolvedCallCount"] == 3
    assert {(c["path"], c["line"], c["revision"]) for c in diag["unresolvedCalls"]} == {
        ("old.py", 2, "base"), ("new.py", 2, "head"), ("shared.py", 2, "head"),
    }


def test_diagnostics_and_existing_tests_survive_llm(tmp_path):
    before = {"lib.py": "def run(): return 1\n", "bad.py": "def broken(:\n", "old.py": "if\n",
              "test_lib.py": "def test_run(): run()\ndef test_old(): pass\n"}
    after = {"lib.py": "def run():\n" + "    external()\n" * 55, "old.py": "pass\n", "new.py": "if\n",
             "test_lib.py": "def test_run(): run()\ndef test_new(): pass\n"}
    reply = json.dumps({"headline": "检查运行逻辑", "testSuggestions": ["新建议"], "existingTests": [],
                        "riskPoints": [{"title": "风险", "anchors": [{"path": "lib.py", "line": 57}]}]})
    with patch.object(llm_service, "call_llm", return_value=reply):
        result = compare(tmp_path, before, after, llm_cfg={"api_key": "fake", "model": "mock"}, use_llm=True)
    diag = result["diagnostics"]
    assert diag["parseErrorFiles"] == 3 and diag["parseErrorFilePaths"] == ["bad.py", "new.py", "old.py"]
    assert diag["unresolvedCallCount"] == 55 and len(diag["unresolvedCalls"]) == 50
    assert diag["unresolvedCalls"][0] == {"caller": "run", "target": "external", "path": "lib.py",
                                          "line": 2, "revision": "head"}
    assert diag["skippedFiles"] == [] and not diag["truncated"] and diag["truncationReason"] == ""
    assert result["status"] == "partial" and result["llmStatus"] == "generated"
    assert result["plainSummary"]["testSuggestions"] == ["新建议"]
    assert result["plainSummary"]["metadata"]["droppedAnchorsCount"] == 1
    assert result["existingTests"] == [
        {"symbolName": name, "path": "test_lib.py", "line": line, "revision": revision, "source": source,
         "status": "not_run"}
        for name, line, revision, source in (("test_run", 1, "head", "static_call"),
                                             ("test_new", 2, "head", "changed_test"),
                                             ("test_old", 2, "base", "changed_test"))
    ]


def check_graph(graph):
    assert set(graph) == {"base", "head", "ambiguousCount", "hasEdgeChanges"}
    for side, opposite, delta in (("base", "head", "deleted"), ("head", "base", "added")):
        part = graph[side]
        assert part["revision"] == side and part["sha"]
        nodes = {n["id"]: n for n in part["nodes"]}
        other = {n["id"]: n for n in graph[opposite]["nodes"]}
        assert len(nodes) == len(part["nodes"])
        assert len({edge["id"] for edge in part["edges"]}) == len(part["edges"])
        keys = {"id", "label", "kind", "line", "endLine", "status", "matchedId", "matchStatus"}
        if side == "base":
            keys.add("addedAfterNotes")
        for node in nodes.values():
            assert set(node) == keys and 1 <= node["line"] <= node["endLine"]
            assert node["kind"] in {"entry", "branch", "loop", "try", "call", "action", "return", "exit"}
            assert node["status"] in {"unchanged", "modified", delta}
            if node["matchStatus"] == "exact":
                assert other[node["matchedId"]]["matchedId"] == node["id"]
            else:
                assert node["matchStatus"] in {"ambiguous", "unmatched"} and node["matchedId"] is None
        for edge in part["edges"]:
            assert set(edge) == {"id", "from", "to", "label", "condition", "status"}
            assert edge["from"] in nodes and edge["to"] in nodes
            assert edge["status"] in {"unchanged", "modified", delta}


def links(part):
    labels = {n["id"]: n["label"] for n in part["nodes"]}
    return {(labels[e["from"]], e["label"], labels[e["to"]]) for e in part["edges"]}


def test_python_flow_diff_branches_loops_handlers_and_alignment(tmp_path):
    before = """def process(xs):
    prepare()
    if xs:
        save(1)
    elif retry():
        wait()
    else:
        return 0
    for x in xs:
        if x < 0:
            break
        use(x)
    while busy():
        tick()
    try:
        read()
    except IOError:
        recover()
    finally:
        close()
    obsolete()
    echo()
    echo()
    return 1
"""
    after = (before.replace("if xs:", "if ready(xs):").replace("save(1)", "save(2)")
             .replace("    obsolete()", "    notify()"))
    result = compare(tmp_path, {"main.py": before}, {"main.py": after})
    flow, = result["flowComparisons"]
    assert flow["beforeSteps"] and flow["afterSteps"]
    graph = flow["flowGraph"]
    check_graph(graph)
    assert graph["head"]["sha"] == "WORKTREE"
    assert graph["ambiguousCount"] > 0 and graph["hasEdgeChanges"]
    nodes = {n["label"]: n for n in graph["base"]["nodes"]}
    assert nodes["echo()"]["matchStatus"] == "ambiguous"
    assert nodes["obsolete()"]["status"] == "deleted"
    assert nodes["if xs"]["status"] == nodes["save(1)"]["status"] == "modified"
    assert "notify()" in nodes["close()"]["addedAfterNotes"][0]
    assert {"modified", "deleted"} <= {e["status"] for e in graph["base"]["edges"]}
    assert {("if xs", "True", "save(1)"), ("if xs", "False", "if retry()"),
            ("save(1)", "", "for x in xs"), ("wait()", "", "for x in xs"),
            ("for x in xs", "loop", "if x < 0"), ("for x in xs", "next", "while busy()"),
            ("use(x)", "back", "for x in xs"), ("break", "break", "while busy()"),
            ("tick()", "back", "while busy()"), ("try / except 异常保护", "normal", "read()"),
            ("try / except 异常保护", "except", "recover()"), ("recover()", "finally", "close()"),
            ("read()", "finally", "close()"), ("return 0", "return", "退出")} <= links(graph["base"])


def test_complex_python_constructs_are_disclosed(tmp_path):
    after = """async def run(items):
    async with manager():
        work()
    with resource():
        save()
    match items:
        case []:
            pass
    ids = [x.id for x in items]
    raise ValueError()
"""
    result = compare(tmp_path, {"a.py": "async def run(items): pass\n"}, {"a.py": after})
    graph = result["flowComparisons"][0]["flowGraph"]
    check_graph(graph)
    assert len(graph["head"]["collapsedComplexSyntax"]) == 4
    assert ("raise ValueError()", "raise", "退出") in links(graph["head"])


def test_kotlin_cfg_preserves_branches_loops_and_exception_paths(tmp_path):
    source = """fun run(xs: List<Int>): Int {
    if (xs.isEmpty()) return 0 else start()
    for (x in xs) { save(x) }
    while (busy()) { tick() }
    val count = if (valid()) size() else 0
    try { read() } catch (e: Exception) { recover() } finally { close() }
    when (xs.size) { 1 -> single(); else -> many() }
    xs.forEach { notify(it) }
    class Local { fun deferred() = hidden() }
    throw IllegalArgumentException()
}
"""
    after = source.replace("start()", "start()\n    check()").replace("return 0", "return -1")
    report = compare(tmp_path, {"App.kt": source}, {"App.kt": after})
    graph = report["flowComparisons"][0]["flowGraph"]
    check_graph(graph)
    assert graph["hasEdgeChanges"]
    head = graph["head"]
    assert len(head["collapsedComplexSyntax"]) == 3
    assert {("xs.isEmpty()", "True", "return -1"), ("xs.isEmpty()", "False", "start()"),
            ("return -1", "return", "退出"), ("for (x in xs)", "loop", "save(x)"),
            ("save(x)", "back", "for (x in xs)"), ("while (busy())", "loop", "tick()"),
            ("valid()", "True", "size()"), ("valid()", "False", "0"),
            ("try / catch / finally", "except", "recover()"), ("read()", "finally", "close()"),
            ("throw IllegalArgumentException()", "throw", "退出")} <= links(head)
    assert any("check()" in note for n in graph["base"]["nodes"] for note in n["addedAfterNotes"])


def test_anchor_sanitizer_preserves_list_api_and_counts_rejections():
    bad = ["unknown", "12a", None, True, False, {}, [], 1.4, -1, 0, "0", 4, "9" * 5000]
    anchors = [{"path": "a.py", "line": line} for line in bad]
    anchors += [{"path": "a.py", "line": "2", "end": {}}, {"path": "a.py", "line": 3, "end": 50}]
    stats = {}
    valid = llm_service.sanitize_anchors(anchors, {"a.py"}, {"a.py": 3}, stats=stats)
    assert [(a["line"], a["end"]) for a in valid] == [(2, 2), (3, 3)]
    assert stats["droppedAnchorsCount"] == len(bad)
    assert llm_service.sanitize_anchors([anchors[-1]], {"a.py"})[0]["end"] == 50


@pytest.mark.parametrize("provider", ["openai_compatible", "gemini", "anthropic"])
def test_explanation_metadata_from_provider(provider):
    body = json.dumps({"summary": "变更", "flowNarrative": "处理", "impactSummary": "影响",
                       "riskPoints": [{"title": "核对", "anchors": [{"path": "a.py", "line": "unknown"}]}],
                       "testSuggestions": "检查返回值"})
    usage = {"total_tokens": 42}
    payload = {
        "openai_compatible": {"choices": [{"message": {"content": body}}], "usage": usage},
        "gemini": {"candidates": [{"content": {"parts": [{"text": body}]}}], "usageMetadata": usage},
        "anthropic": {"content": [{"type": "text", "text": body}], "usage": usage},
    }[provider]
    cfg = {"model": "fake", "provider": provider, "api_key": "fake", "base_url": "https://example.invalid"}
    with patch.object(llm_service.httpx, "post", return_value=httpx.Response(200, json=payload)):
        result = llm_service.explain_change_with_llm(cfg, {}, {"a.py"})
    metadata = result["metadata"]
    assert metadata["usage"] == usage and metadata["promptVersion"] == "impact-explain-v2"
    assert type(metadata["latencyMs"]) is int and metadata["latencyMs"] >= 0
    assert metadata["droppedAnchorsCount"] == 1
    assert result["headline"] == "变更" and result["testSuggestions"] == ["检查返回值"]


@pytest.mark.parametrize("payload", [
    [{"headline": "invalid root"}], {"riskPoints": 1}, {"riskPoints": {}}, {"riskPoints": "oops"},
    {"riskPoints": None}, {"testSuggestions": 2}, {"summary": {}}, {"impactSummary": []}, {"flowNarrative": False},
])
def test_reject_malformed_explanations(payload):
    with patch.object(llm_service, "call_llm", return_value=json.dumps(payload)), pytest.raises(llm_service.LLMError):
        llm_service.explain_change_with_llm({"model": "mock"}, {}, set())


@pytest.mark.parametrize("reply", ['{"headline":"partial","riskPoints":42}', TypeError("formatting")])
def test_explanation_failure_preserves_static_report(repository, reply):
    repo, base, head = repository
    with patch.object(llm_service, "call_llm", side_effect=[reply]):
        result = repo_analyzer.analyze_change(repo, "Repo", base, head, use_llm=True, llm_cfg={"api_key": "fake"})
    assert result["status"] == "partial" and result["llmStatus"] == "failed"
    assert result["plainSummary"]["mode"] == "heuristic" and result["plainSummary"]["riskPoints"]
    assert result["plainSummary"]["llmError"] and result["fileChanges"][0]["diff"]
    assert result["flowComparisons"][0]["flowGraph"]["hasEdgeChanges"] is False


def test_topology_anchors_and_foreign_key_rules(tmp_path):
    git.git(tmp_path, "init", "-q")
    write(tmp_path, {
        "api/routes.py": "from store.data import load\ndef fetch():\n" + "    load()\n" * 12,
        "store/data.py": "def load(): return 1\n",
        "store/models.py": (
            "class User:\n    __tablename__ = 'users'\n    id: int\n"
            "class Post:\n    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'))\n"
            + "".join(f"    field_{i}: str\n" for i in range(24))
            + "class Badge:\n    owner = models.ForeignKey(User, on_delete=models.PROTECT)\n"
        ),
    })
    git.git(tmp_path, "add", ".")
    git.create_commit(tmp_path, "tables", identity=("Local", "test@example.invalid"))
    graph = topology_builder.build_topology(tmp_path, "Sample", "HEAD")
    edge, = graph["l1"]["edges"]
    assert {e["kind"] for e in graph["l1"]["semanticEdges"]} == {"call", "import"}
    assert edge["kind"] == "call" and edge["evidence"] == {"call": 12, "import": 1}
    assert 2 <= len(edge["anchors"]) <= 8
    assert {1, 3} <= {a["line"] for a in edge["anchors"]}
    assert all(a["path"] == "api/routes.py" and a["label"] for a in edge["anchors"])
    model = next(n for n in graph["dataGraph"]["nodes"] if n["subtitle"] == "Post")
    assert len(model["fields"]) == 20 and model["fieldCount"] == 25
    assert model["fields"][0]["onDelete"] == "CASCADE"
    assert {(e["kind"], e["onDelete"], e["anchors"][0]["line"]) for e in graph["dataGraph"]["edges"]} == {
        ("foreignKey", "CASCADE", 5), ("foreignKey", "PROTECT", 31),
    }


def test_kotlin_build_and_room_anchors(tmp_path):
    git.git(tmp_path, "init", "-q")
    write(tmp_path, {
        "api/build.gradle.kts": 'dependencies {\n    implementation(project(":db"))\n}\n',
        "api/src/main/kotlin/App.kt": "fun run() = 1\n",
        "db/src/main/kotlin/Entities.kt": """@Entity
data class Account(@PrimaryKey val id: Int)
@Entity(foreignKeys = [
    ForeignKey(entity = Account::class, parentColumns = ["id"],
               childColumns = ["owner"], onDelete = ForeignKey.SET_NULL)])
data class Run(val owner: Int?)
""",
    })
    git.git(tmp_path, "add", ".")
    git.create_commit(tmp_path, "room", identity=("Local", "test@example.invalid"))
    graph = topology_builder.build_topology(tmp_path, "Sample", "HEAD")
    build, = graph["l1"]["edges"]
    assert build["kind"] == "build" and build["anchors"][0]["path"] == "api/build.gradle.kts"
    assert build["anchors"][0]["line"] == 2
    fk, = graph["dataGraph"]["edges"]
    assert fk["onDelete"] == "SET_NULL" and fk["anchors"][0]["line"] == 4


def test_mixed_internal_dependencies_and_implicit_foreign_keys_have_navigation(tmp_path):
    git.git(tmp_path, "init", "-q")
    write(tmp_path, {
        "app/engine/control/start.py": "from ..data.db import read\ndef start(): read()\n",
        "app/engine/data/db.py": ("def read(): return 1\nclass Account:\n    id: int\n"
                                  "class Record:\n    owner = models.ForeignKey(Account)\n"),
    })
    git.git(tmp_path, "add", ".")
    git.create_commit(tmp_path, "links", identity=("Local", "test@example.invalid"))
    graph = topology_builder.build_topology(tmp_path, "Example", "HEAD")
    links = graph["l2"]["engine"]["semanticEdges"]
    assert {(e["kind"], e["anchors"][0]["line"]) for e in links} == {("import", 1), ("call", 2)}
    fk, = graph["dataGraph"]["semanticEdges"]
    assert fk["kind"] == "foreignKey" and fk["anchors"][0]["line"] == 5
