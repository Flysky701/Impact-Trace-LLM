from concurrent.futures import ThreadPoolExecutor
from shutil import copytree
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app import git_service as git
from app.config import Settings
from app.main import create_app
from app.models import Project, User
from app.security import PASSWORDS
from conftest import login


@pytest.fixture
def server_settings(tmp_path):
    settings = Settings(f"sqlite:///{(tmp_path / 'server.db').as_posix()}", (tmp_path,),
                        frontend_dist=tmp_path / "no-build", mode="server", public_url="https://impact.example.test")
    app = create_app(settings)
    password_hash = PASSWORDS.hash("testing-password")
    with app.state.sessions() as db:
        db.add_all(User(username=name, role=role, password_hash=password_hash) for name, role in (
            ("dev", "developer"), ("review", "reviewer"), ("other", "developer"),
            ("next-review", "reviewer"), ("admin", "admin"),
        ))
        db.commit()
    return settings, app


def create_client(app):
    return TestClient(app, base_url="https://impact.example.test", headers={"X-Requested-With": "ImpactTrace"})


def test_admin_assignment_and_server_git_identity(server_settings, repository, tmp_path):
    _, app = server_settings
    repo, _, _ = repository
    params = {"name": "Example", "repository_path": str(repo), "owner_id": 1, "reviewer_id": 2}
    with create_client(app) as client:
        login(client)
        assert client.get("/api/config").json()["can_create_projects"] is False
        assert client.get("/api/admin/project-setup").status_code == 403
        assert client.post("/api/projects", json=params).status_code == 403
        login(client, "review")
        assert client.post("/api/projects", json=params).status_code == 403
        login(client, "admin")
        setup = client.get("/api/admin/project-setup").json()
        assert setup["enabled"] is True
        assert setup["repository_roots"] == [str(tmp_path)]
        assert {u["username"] for u in setup["developers"]} == {"dev", "other"}
        assert {u["username"] for u in setup["reviewers"]} == {"review", "next-review"}
        assert setup["projects"] == []
        for invalid in ({"owner_id": None}, {"owner_id": 2}, {"reviewer_id": 3}):
            assert client.post("/api/projects", json=params | invalid).status_code == 422
        response = client.post("/api/projects", json=params)
        assert response.status_code == 201, response.json()
        project = response.json()
        route = f"/api/projects/{project['id']}"
        assert client.get("/api/admin/project-setup").json()["projects"] == [project]
        assert client.get(f"{route}/files?revision=HEAD").status_code == 200
        assert client.get(f"{route}/topology").status_code == 200
        assert client.get("/api/projects").json() == [project]
        assert client.post("/api/projects", json=params | {"repository_path": str(repo / '..' / repo.name),
                                                           "owner_id": 3}).status_code == 409
        clone = tmp_path / "independent-clone"
        copytree(repo, clone)
        single = client.post("/api/projects", json=params | {"repository_path": str(clone), "owner_id": 3,
                                                             "reviewer_id": None})
        assert single.status_code == 201 and single.json()["member_count"] == 1
        linked = tmp_path / "linked-worktree"
        git.git(repo, "worktree", "add", "--detach", str(linked), "HEAD")
        assert client.post("/api/projects", json=params | {"repository_path": str(linked), "owner_id": 3}).status_code == 409
        login(client, "other")
        assert client.get(route).status_code == 404
        assert client.patch(route, json={"name": "Unrelated"}).status_code == 404
        assert client.post(f"{route}/git/stage", json={"all": True}).status_code == 404
        login(client, "dev")
        edited = client.patch(route, json={"name": "Owner edit", "description": "Owner description"})
        assert edited.status_code == 200
        assert edited.json() == project | {"name": "Owner edit", "description": "Owner description"}
        assert client.get(f"{route}/files?revision=HEAD").status_code == 200

        (repo / ".git" / "info" / "exclude").write_text("ignored.txt\n", encoding="utf-8")
        (repo / "ignored.txt").write_text("An ignored file\n", encoding="utf-8")
        (repo / "visible.txt").write_text("An untracked file\n", encoding="utf-8")
        assert client.get(f"{route}/git/diff", params={"file": "ignored.txt"}).json()["diff"] == ""
        assert "+An untracked file" in client.get(f"{route}/git/diff", params={"file": "visible.txt"}).json()["diff"]

        git.git(repo, "config", "--unset", "user.name")
        git.git(repo, "config", "--unset", "user.email")
        (repo / "sample.py").write_text("def hello():\n    return 3\n", encoding="utf-8")
        assert client.post(f"{route}/git/stage", json={"all": True}).status_code == 200
        response = client.post(f"{route}/git/commit", json={"message": "Record team change"})
        assert response.status_code == 201, response.json()
        assert response.json()["author"] == "dev"
        assert response.json()["email"] == "impacttrace-user-1@users.noreply.invalid"
        assert git.git(repo, "log", "-1", "--format=%cn").strip() == b"dev"
        assert git.git(repo, "config", "--local", "--get", "user.name", check=False).returncode == 1

        login(client, "review")
        assert client.get(route).status_code == 200
        assert client.patch(route, json={"name": "Cannot transfer", "owner_id": 3}).status_code == 403
        assert client.post(f"{route}/git/commit", json={"message": "Not authorized"}).status_code == 403
        login(client, "admin")
        response = client.patch(route, json={"name": "Assigned", "reviewer_id": 4,
                                             "owner_id": 3, "repository_path": str(clone)})
        assert response.status_code == 200, response.json()
        assert response.json() == edited.json() | {"name": "Assigned", "reviewer_id": 4}
        login(client, "review")
        assert client.get(route).status_code == 404
        login(client, "next-review")
        assert client.get(route).status_code == 200


def test_server_checkout_registration_is_unique_under_concurrency(server_settings, repository):
    settings, app = server_settings
    second_app = create_app(settings)
    barrier = Barrier(2)

    def register(current_app, owner_id):
        with create_client(current_app) as client:
            login(client, "admin")
            barrier.wait(timeout=5)
            return client.post("/api/projects", json={"name": "Concurrent", "repository_path": str(repository[0]),
                                                       "owner_id": owner_id, "reviewer_id": 2}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = [pool.submit(register, app, 1), pool.submit(register, second_app, 3)]
        assert sorted(response.result() for response in responses) == [201, 409]


def test_server_refuses_duplicate_checkout_in_an_imported_database(server_settings, repository):
    _, app = server_settings
    with app.state.sessions() as db:
        db.add_all(Project(name=f"Legacy {owner}", repository_path=str(repository[0]), owner_id=owner,
                           reviewer_id=2, created_at=1) for owner in (1, 3))
        db.commit()
    with pytest.raises(RuntimeError, match="多个项目引用同一个工作副本"), create_client(app):
        pytest.fail("A server should require unique worktrees before serving imported projects")


def test_fetch_updates_only_origin_tracking_refs(server_settings, repository, tmp_path):
    _, app = server_settings
    repo, base, head = repository
    bare = tmp_path / "upstream.git"
    bare.mkdir()
    git.git(bare, "init", "--bare", "-q")
    copytree(repo / ".git" / "objects", bare / "objects", dirs_exist_ok=True)
    for ref in ("feature", "collision", "tag-collision", "功能"):
        git.git(bare, "--git-dir=.", "update-ref", f"refs/heads/{ref}", head)
    git.git(repo, "branch", "origin/collision", base)
    git.git(repo, "tag", "origin/tag-collision", base)
    git.git(repo, "update-ref", "refs/remotes/origin/stale", base)
    git.git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/stale")
    git.git(repo, "branch", "local-marker", base)
    (repo / "sample.py").write_text("def hello():\n    return 4\n", encoding="utf-8")
    git.git(repo, "add", "sample.py")
    (repo / "sample.py").write_text("def hello():\n    return 5\n", encoding="utf-8")
    status = git.git(repo, "status", "--porcelain")
    staged = git.git(repo, "diff", "--cached")
    unstaged = git.git(repo, "diff")

    with create_client(app) as client:
        login(client, "admin")
        project = client.post("/api/projects", json={"name": "Sync origin", "repository_path": str(repo),
                                                        "owner_id": 1, "reviewer_id": 2}).json()
        route = f"/api/projects/{project['id']}"
        login(client)
        assert client.get(f"{route}/refs").json()["has_origin"] is False
        assert client.post(f"{route}/git/fetch").status_code == 422
        # Use Git's native transport helper to run upload-pack directly, without an MSYS shell.
        git.git(repo, "config", "protocol.ext.allow", "always")
        escaped = bare.as_posix().replace("%", "%%").replace(" ", "% ")
        git.git(repo, "remote", "add", "origin", f"ext::git upload-pack {escaped}")
        # A configured mapping to a local branch must be ignored during browser fetch.
        git.git(repo, "config", "--add", "remote.origin.fetch", "+refs/heads/feature:refs/heads/local-marker")
        login(client, "review")
        assert client.post(f"{route}/git/fetch").status_code == 403
        login(client, "other")
        assert client.post(f"{route}/git/fetch").status_code == 404
        login(client)
        response = client.post(f"{route}/git/fetch")
        assert response.status_code == 200, response.json()
        result = response.json()
        assert result["has_origin"] is True
        assert result["head_sha"] == head
        assert {row["name"]: row["sha"] for row in result["remote_branches"]} == {
            "origin/feature": head, "origin/功能": head,
        }
        assert git.resolve_revision(repo, "origin/feature") == head
        assert git.resolve_revision(repo, "origin/功能") == head
        response = client.post(f"{route}/analyses", json={"task_type": "pull_request", "title": "From origin",
                                                         "base_ref": base, "head_ref": "origin/feature"})
        assert response.status_code == 201, response.json()
        assert response.json()["head_sha"] == head
        assert git.resolve_revision(repo, "local-marker") == base
        assert git.git(repo, "status", "--porcelain") == status
        assert git.git(repo, "diff", "--cached") == staged
        assert git.git(repo, "diff") == unstaged
