import json
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import git_service as git, topology_builder
from app.config import Settings
from app.main import create_app
from app.models import LoginSession, MaintenanceNote, Project, RepoTopologyCache, User, database
from app.security import PASSWORDS, token_digest
from conftest import create_project, login


def write_sources(repo, files):
    for path, source in files.items():
        file = repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source, encoding="utf-8")
    git.git(repo, "add", ".")
    git.git(repo, "commit", "-qm", "Add topology sources")


def test_sqlite_migrates_legacy_notes_in_place(tmp_path):
    path = tmp_path / "previous.db"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript("""
            CREATE TABLE maintenance_notes (
                id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, author_id INTEGER NOT NULL,
                target_type VARCHAR(30) NOT NULL, target_key VARCHAR(300) NOT NULL,
                target_label VARCHAR(200) NOT NULL, kind VARCHAR(30) NOT NULL, title VARCHAR(200) NOT NULL,
                content TEXT NOT NULL, resolved INTEGER NOT NULL, created_at INTEGER NOT NULL
            );
            INSERT INTO maintenance_notes VALUES
                (9, 1, 2, 'module', 'table.core', '存储', 'pitfall', '旧批注', '保留内容', 1, 100);
        """)
    url = f"sqlite:///{path.as_posix()}"
    engine, sessions = database(url)
    with sessions() as db:
        note = db.get(MaintenanceNote, 9)
        assert (note.title, note.content, note.resolved, note.created_at) == ("旧批注", "保留内容", 1, 100)
        assert (note.file_path, note.line_number, note.task_id) == ("", 0, None)
        note.file_path, note.line_number = "table/core.py", 42
        db.commit()
    engine.dispose()
    engine, sessions = database(url)
    try:
        with sessions() as db:
            note = db.get(MaintenanceNote, 9)
            assert (note.file_path, note.line_number) == ("table/core.py", 42)
        with engine.connect() as connection:
            assert any(row[2:5] == ("analysis_tasks", "task_id", "id")
                       for row in connection.exec_driver_sql("PRAGMA foreign_key_list(maintenance_notes)"))
    finally:
        engine.dispose()


def test_admin_users_and_dynamic_project_access(client, app, repository, admin):
    project = create_project(client, repository)
    route = f"/api/projects/{project['id']}"
    accounts = "/api/admin/users"
    assert client.get(accounts).status_code == 403
    assert client.get("/api/users/assignable").status_code == 200
    login(client, "review")
    assert client.get("/api/users/assignable").status_code == 403
    login(client, admin)
    assert client.get("/api/config").json()["mode"] == "local"
    assert client.get(f"{route}/topology").status_code == 200
    assert client.get("/api/projects").json() == [project]
    payload = {"username": "new-member", "password": "starter-password", "role": "user"}
    for bad in ({"username": " "}, {"password": "abc"}, {"role": "reviewer"}):
        assert client.post(accounts, json=payload | bad).status_code == 422
    response = client.post(accounts, json=payload)
    assert response.status_code == 201
    member = response.json()
    uid = member["id"]
    assert member == {"id": uid, "username": "new-member", "role": "user"}
    assert client.post(accounts, json=payload | {"username": " new-member "}).status_code == 409
    assert client.patch(f"{accounts}/99999", json={"role": "admin"}).status_code == 404
    assert client.patch(f"{accounts}/{uid}", json={"role": "admin"}).json()["role"] == "admin"
    assert client.patch(f"{accounts}/{uid}", json={"role": "user", "password": "testing-password"}).json() == member
    assert client.post("/api/auth/login", json={"username": "new-member", "password": "starter-password"}).status_code == 401
    assert client.put(f"{route}/members", json={"user_id": 99999, "access_level": "viewer"}).status_code == 404
    assert client.put(f"{route}/members", json={"user_id": uid, "access_level": "unknown"}).status_code == 422
    assert client.put(f"{route}/members", json={"user_id": uid, "access_level": "viewer"}).json() == (
        member | {"access_level": "viewer", "is_owner": False}
    )
    accounts_by_id = {user["id"]: user for user in client.get(accounts).json()["users"]}
    assert accounts_by_id[uid]["memberships"] == [
        {"project_id": project["id"], "project_name": "Demo", "access_level": "viewer"},
    ]
    assert accounts_by_id[project["owner_id"]]["memberships"][0]["access_level"] == "maintainer"
    assert next(user for user in accounts_by_id.values() if user["role"] == "admin")["memberships"] == []

    task = client.post(f"{route}/analyses", json={"title": "管理员分析"}).json()
    note = {"target_type": "file", "target_key": "sample.py", "target_label": "样例",
            "title": "待查问题", "content": "验证批注权限", "kind": "issue"}
    note_id = client.post(f"{route}/notes", json=note).json()["id"]
    assert client.post(f"{route}/git/branches", json={"name": "admin-workbench"}).status_code == 201
    login(client, "new-member")
    visible, = client.get("/api/projects").json()
    assert (visible["my_access"], visible["member_count"]) == ("viewer", 3)
    assert len(client.get(f"{route}/members").json()) == 3
    assert client.get(f"{route}/notes").json()[0]["id"] == note_id
    assert client.get(f"{route}/topology").status_code == 200
    assert client.put(f"{route}/members", json={"user_id": uid, "access_level": "maintainer"}).status_code == 403
    assert client.delete(f"{route}/members/2").status_code == 403
    for endpoint, body in (
        ("git/stage", {"all": True}), ("git/unstage", {"all": True}), ("git/commit", {"message": "blocked"}),
        ("git/branches", {"name": "blocked"}), ("git/fetch", None), ("analyses", {"title": "blocked"}),
        (f"analyses/{task['id']}/reviews", {"verdict": "approved", "comment": "blocked", "test_notes": "未运行"}),
        ("notes", note),
    ):
        assert client.post(f"{route}/{endpoint}", json=body).status_code == 403
    assert client.patch(f"{route}/notes/{note_id}", json={"resolved": True}).status_code == 403
    assert client.delete(f"{route}/notes/{note_id}").status_code == 403

    login(client, admin)
    client.put(f"{route}/members", json={"user_id": uid, "access_level": "collaborator"}).raise_for_status()
    login(client, "new-member")
    (repository[0] / "sample.py").write_text("def hello():\n    return 3\n", encoding="utf-8")
    assert client.post(f"{route}/git/stage", json={"all": True}).status_code == 200
    assert client.post(f"{route}/git/commit", json={"message": "Collaborator change"}).status_code == 201
    assert client.post(f"{route}/analyses/{task['id']}/reviews", json={
        "verdict": "approved", "comment": "checked", "test_notes": "仅查阅差异",
    }).status_code == 201
    assert client.patch(f"{route}/notes/{note_id}", json={"resolved": True}).status_code == 200
    assert client.delete(f"{route}/notes/{note_id}").status_code == 204
    assert client.get("/api/config").json()["can_create_projects"] is True
    assert client.post("/api/projects", json={"name": "Own", "repository_path": str(repository[0])}).status_code == 201

    login(client, admin)
    client.put(f"{route}/members", json={"user_id": uid, "access_level": "maintainer"}).raise_for_status()
    login(client, "new-member")
    assert client.delete(f"{route}/members/{project['owner_id']}").status_code == 422
    assert client.put(f"{route}/members", json={"user_id": 2, "access_level": "maintainer"}).status_code == 200
    login(client, "review")
    assert client.get("/api/users/assignable").status_code == 200
    assert client.get(f"/api/users/assignable?project_id={project['id']}").status_code == 200
    assert client.post(f"{route}/git/branches", json={"name": "reviewer-maintainer"}).status_code == 403
    saved = client.post(f"{route}/notes", json=note).json()
    assert client.patch(f"{route}/notes/{saved['id']}", json={"resolved": True}).json()["resolved"]
    assert client.delete(f"{route}/notes/{saved['id']}").status_code == 204
    login(client, "new-member")
    assert client.delete(f"{route}/members/2").status_code == 204
    with app.state.sessions() as db:
        assert db.get(Project, project["id"]).reviewer_id is None
    assert client.delete(f"{route}/members/{uid}").status_code == 204
    assert client.get(f"{route}/members").status_code == 404
    login(client, "review")
    assert client.get(f"{route}/topology").status_code == 404


def test_local_switch_rotates_session_and_server_disables_routes(client, app, admin, tmp_path):
    assert client.get("/api/dev/accounts").status_code == 401
    login(client)
    account = next(row for row in client.get("/api/dev/accounts").json() if row["username"] == admin)
    previous = client.cookies["impact_session"]
    assert client.post("/api/dev/switch-user", json={"user_id": 99999}).status_code == 404
    response = client.post("/api/dev/switch-user", json={"user_id": account["id"]})
    assert response.json() == account
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "samesite=strict" in response.headers["set-cookie"].lower()
    assert client.get("/api/auth/me").json() == account
    with app.state.sessions() as db:
        assert db.get(LoginSession, token_digest(previous)) is None

    public = "https://impact.test"
    server = create_app(Settings("sqlite://", (tmp_path,), mode="server", public_url=public))
    with server.state.sessions() as db:
        db.add_all(User(username=name, role=role, password_hash=PASSWORDS.hash("testing-password"))
                   for name, role in (("admin", "admin"), ("dev", "user")))
        db.commit()
    with TestClient(server, base_url=public, headers={"X-Requested-With": "ImpactTrace"}) as remote:
        login(remote, "admin")
        assert remote.get("/api/dev/accounts").status_code == 404
        assert remote.post("/api/dev/switch-user", json={"user_id": 2}).status_code == 404
        assert remote.post("/api/admin/users", json={"username": "unsafe", "password": "12345678", "role": "user"}).status_code == 422
        assert remote.patch("/api/admin/users/2", json={"password": "12345678"}).status_code == 422
        login(remote)
        assert remote.get("/api/ai/status").json()["can_configure"] is False
        assert remote.get("/api/settings/llm").status_code == 403


def test_review_quorum_uses_effective_legacy_members(client, app, repository):
    repo, base, head = repository
    with app.state.sessions() as db:
        project = Project(name="Imported", repository_path=str(repo), owner_id=3, reviewer_id=2, created_at=1)
        db.add(project)
        db.commit()
    route = f"/api/projects/{project.id}"
    login(client, "other")
    assert client.get(route).json()["member_count"] == 2
    assert {m["id"]: m["access_level"] for m in client.get(f"{route}/members").json()} == {
        3: "maintainer", 2: "collaborator",
    }
    task = client.post(f"{route}/analyses", json={
        "title": "Inspect imported project", "task_type": "pull_request", "base_ref": base, "head_ref": head,
    }).json()
    reviews = f"{route}/analyses/{task['id']}/reviews"
    review = {"verdict": "approved", "comment": "Verified", "test_notes": "仅做代码走读"}
    denied = client.post(reviews, json=review)
    assert denied.status_code == 403 and "其他成员" in denied.json()["detail"]
    assert client.put(f"{route}/members", json={"user_id": 2, "access_level": "viewer"}).status_code == 200
    assert client.get(route).json()["reviewer_id"] == 2
    assert client.post(reviews, json=review).status_code == 201
    login(client, "review")
    assert client.get(route).json()["my_access"] == "viewer"
    assert client.post(reviews, json=review).status_code == 403


def test_python_topology_cache_and_live_anchored_notes(client, app, repository, monkeypatch):
    repo = repository[0]
    control, dispatch = "src/engine/control/control.py", "src/engine/control/dispatch.py"
    recognize = "src/engine/recognition/recognize.py"
    write_sources(repo, {
        control: "from .dispatch import dispatch\nfrom ..recognition.recognize import recognize as identify\n"
                 "def start_control(frame):\n    result = identify(frame)\n    if result:\n        dispatch(result)\n    return result\n",
        dispatch: "def dispatch(result):\n    return result\n",
        recognize: "def recognize(frame):\n    return bool(frame)\n",
        "storage/models.py": (
            "class Account:\n    __tablename__ = 'accounts'\n    id: Mapped[int] = mapped_column(primary_key=True)\n"
            "class Session:\n    __tablename__ = 'sessions'\n"
            "    account_id: Mapped[int] = mapped_column(ForeignKey('accounts.id'))\n"
        ),
        "tests/test_fake.py": "def test_fake():\n    pass\n",
    })
    sha = git.resolve_revision(repo, "HEAD")
    route = f"/api/projects/{create_project(client, repository)['id']}"
    builds = []
    original = topology_builder.build_topology

    def counted(repo, name, revision):
        builds.append(revision)
        return original(repo, name, revision)

    monkeypatch.setattr(topology_builder, "build_topology", counted)
    graph = client.get(f"{route}/topology").json()
    assert graph["revision"] == sha and graph["language"] == "python"
    assert {node["id"] for node in graph["l1"]["nodes"]} == {"root", "engine", "storage"}
    engine = graph["l2"]["engine"]
    nodes = {node["title"]: node for node in engine["nodes"]}
    source, target = nodes["控制调度"]["id"], nodes["画面识别"]["id"]
    assert engine["edges"] == [{"from": source, "to": target, "weight": 2, "evidence": {"call": 1, "import": 1}}]
    components = graph["l3"][source]
    assert {node["subtitle"] for node in components["nodes"]} == {"control.py", "dispatch.py"}
    assert components["edges"][0]["from"] == control and components["edges"][0]["to"] == dispatch
    flow = components["macroFlows"][0]
    assert flow["when"] and flow["outcome"] and 3 <= len(flow["steps"]) <= 6
    tables = {node["subtitle"]: node for node in graph["dataGraph"]["nodes"]}
    assert graph["dataGraph"]["edges"] == [
        {"from": tables["sessions"]["id"], "to": tables["accounts"]["id"], "kind": "foreignKey",
         "parentColumns": ["id"], "childColumns": ["account_id"],
         "anchors": [{"path": "storage/models.py", "line": 6, "label": "sessions.account_id → accounts"}]},
    ]
    assert graph["dataGraph"]["edges"] == graph["dataGraph"]["semanticEdges"]

    anc = client.post(f"{route}/analyses", json={"title": "New engine", "base_ref": repository[2]}).json()["id"]
    note = {"target_type": "line", "target_key": control, "target_label": "调度判断", "kind": "issue",
            "title": "检查条件", "content": "确认空结果分支", "file_path": control, "line_number": 5, "task_id": anc}
    assert client.post(f"{route}/notes", json=note | {"file_path": "../control.py"}).status_code == 422
    other = create_project(client, repository, reviewer_id=None)
    assert client.post(f"/api/projects/{other['id']}/notes", json=note).status_code == 404
    saved = client.post(f"{route}/notes", json=note).json()
    assert {key: saved[key] for key in ("file_path", "line_number", "task_id")} == {
        "file_path": control, "line_number": 5, "task_id": anc,
    }
    cached = client.get(f"{route}/topology", params={"revision": sha}).json()
    assert builds == [sha]
    assert next(node for node in cached["l1"]["nodes"] if node["id"] == "engine")["issueCount"] == 1
    assert next(node for node in cached["l2"]["engine"]["nodes"] if node["id"] == source)["issueCount"] == 1
    assert next(node for node in cached["l3"][source]["nodes"] if node["id"] == control)["issueCount"] == 1
    overlaid = topology_builder.overlay_note_counts(graph, [
        {"target_type": "submodule", "target_key": target},
        {"target_type": "flow", "target_key": flow["id"]},
        {"target_type": "module", "target_key": "engine", "resolved": True},
    ])
    assert next(node for node in overlaid["l1"]["nodes"] if node["id"] == "engine")["issueCount"] == 2
    assert all(node["issueCount"] == 0 for node in graph["l1"]["nodes"])
    patched = client.patch(f"{route}/notes/{saved['id']}", json={"resolved": True, "task_id": None, "line_number": 6})
    assert patched.json()["task_id"] is None and patched.json()["line_number"] == 6
    assert client.get(f"{route}/topology").json() == graph
    assert client.get(f"{route}/topology?revision=absent").status_code == 422
    (repo / "src" / "engine" / "control" / "new.py").touch()
    git.git(repo, "add", "src/engine/control/new.py")
    working = client.get(f"{route}/topology?revision=WORKTREE").json()
    assert working["revision"] == "WORKTREE" and working["stats"]["files"] == graph["stats"]["files"] + 1
    (repo / dispatch).unlink()
    assert client.get(f"{route}/topology?revision=WORKTREE").json()["stats"]["files"] == graph["stats"]["files"]
    assert builds == [sha, "WORKTREE", "WORKTREE"]
    with app.state.sessions() as db:
        row, = db.scalars(select(RepoTopologyCache))
        assert json.loads(row.topology_json) == graph

    (repo / recognize).write_text("def recognize(frame):\n    return frame is not None\n", encoding="utf-8")
    git.git(repo, "add", recognize)
    git.git(repo, "commit", "-qm", "Change recognition")
    current = client.get(f"{route}/topology").json()
    assert current["revision"] != sha and builds[-1] == current["revision"]
    analysis = client.post(f"{route}/analyses", json={
        "task_type": "pull_request", "title": "Update recognition", "base_ref": sha, "head_ref": "HEAD",
    }).json()
    assert analysis["result"]["impactTopology"] == {
        "changedL1": ["engine"], "affectedL1": ["engine"],
        "changedL2": sorted([source, target]), "affectedL2": [source],
        "changedFiles": ["src/engine/control/new.py", recognize],
    }


def test_kotlin_topology_build_links_and_business_packages(repository):
    repo = repository[0]
    base = "desktop/src/main/kotlin/com/company/example/"
    control, recognize = base + "control/DesktopAppGraph.kt", base + "recognition/Recognition.kt"
    write_sources(repo, {
        "desktop/build.gradle.kts": 'dependencies { implementation(project(":device")) }\n',
        "device/build.gradle.kts": "",
        control: "package com.company.example.control\n"
                 "import com.company.example.recognition.recognize\nimport demo.device.capture\n"
                 "fun startControl(active: Boolean): Int {\n"
                 "    if (!active) return 0\n    val frame = capture()\n    return recognize(frame)\n}\n",
        recognize: "package com.company.example.recognition\nfun recognize(frame: Int) = frame\n",
        "device/src/main/java/demo/device/Capture.kt": "package demo.device\nfun capture() = 1\n",
        base + "local/Entities.kt": (
            "package demo.local\n"
            "@Entity(tableName = \"accounts\")\ndata class Account(@PrimaryKey val id: Int)\n"
            "@Entity(tableName = \"sessions\", foreignKeys = [ForeignKey(entity = Account::class, "
            "parentColumns = [\"id\"], childColumns = [\"accountId\"])])\n"
            "data class Session(val accountId: Int)\n"
        ),
        "desktop/src/test/kotlin/ControlTest.kt": "fun verifyControl() = true\n",
    })
    graph = topology_builder.build_topology(repo, "Kotlin", "HEAD")
    assert graph["language"] == "kotlin" and graph["stats"]["testFiles"] == 1
    assert {node["id"] for node in graph["l1"]["nodes"]} == {"desktop", "device"}
    edge, = graph["l1"]["edges"]
    assert (edge["from"], edge["to"], edge["evidence"]) == (
        "desktop", "device", {"build": 1, "call": 1, "import": 1},
    )
    desktop = graph["l2"]["desktop"]
    nodes = {node["title"]: node for node in desktop["nodes"]}
    assert set(nodes) == {"控制调度", "画面识别", "本地存储"}
    src, dst = nodes["控制调度"]["id"], nodes["画面识别"]["id"]
    assert desktop["edges"][0]["from"] == src and desktop["edges"][0]["to"] == dst
    assert desktop["externalLinks"][0]["to"] == "device"
    assert graph["l3"][src]["nodes"][0]["subtitle"] == "DesktopAppGraph.kt"
    flows = graph["l3"][src]["macroFlows"]
    assert len(flows) == 1 and len(flows[0]["steps"]) == 3
    assert graph["dataGraph"]["edges"][0]["childColumns"] == ["accountId"]


def test_topology_bounds_group_sizes_and_keeps_omitted_file_membership(repository):
    repo = repository[0]
    primary = {f"engine/control/part_{i:02}.py": ("# Main part\n" * (i + 1)) for i in range(14)}
    write_sources(repo, primary | {
        **{f"engine/part_{i}/runner.py": "# Small domain\n" for i in range(10)},
        **{f"facility_{i}/worker.py": "# Small module\n" for i in range(9)},
    })
    graph = topology_builder.build_topology(repo, "Wide example", "HEAD")
    assert len(graph["l1"]["nodes"]) == 8
    assert any(node["title"] == "其他辅助组件" for node in graph["l1"]["nodes"])
    assert len(graph["l2"]["engine"]["nodes"]) == 9
    assert any(node["title"] == "其他辅助组件" for node in graph["l2"]["engine"]["nodes"])
    control = next(node for node in graph["l2"]["engine"]["nodes"] if node["title"] == "控制调度")
    components = graph["l3"][control["id"]]["nodes"]
    assert len(components) == 12
    omitted = "engine/control/part_00.py"
    assert omitted not in {node["path"] for node in components}
    notes = [{"target_type": "file", "target_key": omitted}]
    overlaid = topology_builder.overlay_note_counts(graph, notes)
    assert next(node for node in overlaid["l2"]["engine"]["nodes"] if node["id"] == control["id"])["issueCount"] == 1
