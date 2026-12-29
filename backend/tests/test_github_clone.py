import stat
import subprocess
from functools import partial
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import git_service as git
from app.config import Settings
from app.main import create_app
from app.models import User
from app.security import PASSWORDS
from conftest import login
from test_server_projects import create_client, server_settings


GITHUB = "https://github.com/Flysky701/LimingjieNN"


@pytest.mark.parametrize("suffix", [
    "", "/", ".git", ".git/", "/tree/main", "/blob/main/README.md", "/commits/main",
    "/commit/abcd", "/pull/3", "/issues/2", "/releases/tag/v1", "/?tab=readme#intro",
])
def test_github_web_urls(suffix):
    assert git.looks_like_remote_url(GITHUB + suffix)
    assert git.normalize_remote_url(GITHUB + suffix) == (GITHUB + ".git", "LimingjieNN")


@pytest.mark.parametrize(("raw", "expected", "slug"), [
    ("http://git.example:8080/a/demo.git/?q=x#f", "http://git.example:8080/a/demo.git", "demo"),
    ("https://gitee.com/team/project/tree/main", "https://gitee.com/team/project.git", "project"),
    ("https://gitlab.com/org/team/project/-/blob/main/foo", "https://gitlab.com/org/team/project.git", "project"),
    ("ssh://git@example.org:2222/a/repo.git/", "ssh://git@example.org:2222/a/repo.git", "repo"),
    ("ssh://git.example/team/demo", "ssh://git.example/team/demo", "demo"),
    ("git@github.com:owner/repo.git", "git@github.com:owner/repo.git", "repo"),
    ("dev@host:team/sub/project/", "dev@host:team/sub/project", "project"),
    ("https://example.org/.a+b-.git", "https://example.org/.a+b-.git", "a-b"),
])
def test_remote_formats(raw, expected, slug):
    assert git.looks_like_remote_url(raw)
    assert git.normalize_remote_url(raw) == (expected, slug)


def test_remote_detection_distinguishes_local_paths():
    for value in (r"C:\repo", "D:/repo", r"C:\user@host\repo", "/srv/git/repo", "relative/path"):
        assert not git.looks_like_remote_url(value)
    for value in ("file:///tmp/repo", "git://host/owner/repo"):
        assert git.looks_like_remote_url(value)


@pytest.mark.parametrize("raw", [
    "", " ", " " + GITHUB, GITHUB + "\n", GITHUB + "\x00", GITHUB + "\x1f", GITHUB + "\x7f",
    "https://host/a b", "https://host/a\tb", "-oProxyCommand=x", "--upload-pack=bad",
    "file:///tmp/repo", "ext::cmd", "ftp://host/repo", "git://host/repo", r"C:\repo",
    "https:///a/b", "ssh://git@/repo", "https://host:", "https://host:0/repo",
    "https://host:65536/repo", "ssh://host:bad/repo", "https://host/", "https://host/a/.git",
    "https://-host/a/b", "https://git.-host/repo", "ssh://-o@host/repo", "git@-host:a/b", "git@h;ost:a/b",
    "https://host/a/-b", "git@host:--upload-pack=bad", "git@host:a/b;cmd", "git@host:a/../b",
    "https://host/a/./b", "https://host/a/../b", "https://host/a/%2e%2e/b", r"https://host/a\..\b",
])
def test_unsafe_remotes_are_rejected(raw):
    with pytest.raises(git.RepositoryError, match=r"[\u4e00-\u9fff]"):
        git.normalize_remote_url(raw)


def test_clone_command_and_destination(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_DIR", "unrelated")
    monkeypatch.setenv("GIT_SSH_COMMAND", "unrelated")
    target = tmp_path / "clones" / "My-Repo"
    with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run, \
            patch.object(git, "verify_repository", return_value=target) as verify:
        assert git.clone_repository(GITHUB + "/tree/main", tmp_path, "../My Repo-") == target
        verify.assert_called_once_with(target, (tmp_path,))
    args, = run.call_args.args
    options = run.call_args.kwargs
    hooks = next(arg for arg in args if arg.startswith("core.hooksPath="))
    hook_path = Path(hooks.split("=", 1)[1])
    assert hook_path.is_absolute() and not hook_path.exists()
    assert args == [
        "git", "--no-pager", "-c", "core.fsmonitor=false", "-c", "core.quotepath=false",
        "-c", hooks, "-c", "credential.interactive=false", "clone", "--no-recurse-submodules",
        "--end-of-options", GITHUB + ".git", str(target),
    ]
    assert options["timeout"] == 180 and options["stdin"] == subprocess.DEVNULL
    assert options["env"]["SSH_ASKPASS_REQUIRE"] == "never"
    assert {k: v for k, v in options["env"].items() if k.startswith("GIT_")} == {
        "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
    }


def test_clone_rejects_redirected_directory(tmp_path, monkeypatch):
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    resolve = Path.resolve

    def redirected(path):
        return outside if path == root / "clones" else resolve(path)

    monkeypatch.setattr(Path, "resolve", redirected)
    with patch.object(subprocess, "run") as run, pytest.raises(git.RepositoryError, match="根目录"):
        git.clone_repository(GITHUB, root)
    run.assert_not_called()
    assert not outside.exists()


@pytest.mark.parametrize(("failure", "message"), [
    ("exit", "访问权限"), ("os", "Git"), ("timeout", "超时"), ("verify", "校验失败"),
])
def test_clone_cleans_incomplete_checkout(tmp_path, monkeypatch, failure, message):
    existing = tmp_path / "clones" / "LimingjieNN"
    existing.mkdir(parents=True)
    (existing / "keep").touch()

    def run(args, **options):
        target = Path(args[-1])
        assert target == existing.with_name("LimingjieNN-2")
        obj = target / ".git" / "objects" / "partial"
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b"partial")
        obj.chmod(stat.S_IREAD)
        if failure == "timeout":
            raise subprocess.TimeoutExpired(args, options["timeout"])
        if failure == "os":
            raise OSError()
        return subprocess.CompletedProcess(args, 1 if failure == "exit" else 0)

    monkeypatch.setattr(subprocess, "run", run)
    with patch.object(git, "verify_repository", side_effect=git.RepositoryError("校验失败")), \
            pytest.raises(git.RepositoryError, match=message):
        git.clone_repository(GITHUB, tmp_path, "...---", timeout=3)
    assert list(existing.parent.iterdir()) == [existing]
    assert (existing / "keep").exists()


@pytest.fixture
def upstream(tmp_path, repository, monkeypatch):
    # Use native upload-pack without an MSYS shell, scoped to these local test repos.
    def transport(path):
        return "ext::git upload-pack " + path.as_posix().replace("%", "%%").replace(" ", "% ")

    bare = tmp_path / "upstream.git"
    local_git = partial(git._run_git, "-c", "protocol.allow=never", "-c", "protocol.ext.allow=always",
                        "-c", f"url.{transport(bare)}.insteadOf={GITHUB}.git")
    monkeypatch.setattr(git, "_run_git", local_git)
    git.git(tmp_path, "clone", "--bare", transport(repository[0]), str(bare))
    return bare


def test_real_clones(tmp_path, upstream, repository):
    assert git.verify_repository is git.repository_path
    first = git.clone_repository(GITHUB, tmp_path)
    assert first == tmp_path / "clones" / "LimingjieNN"
    assert git.verify_repository(first, (tmp_path,)) == first
    assert git.clone_repository(GITHUB, tmp_path) == first.with_name("LimingjieNN-2")
    assert git.clone_repository(GITHUB, tmp_path) == first.with_name("LimingjieNN-3")
    git.git(upstream, "--git-dir=.", "branch", "new-feature", repository[1])
    refs = git.fetch_origin(first)
    assert refs["head_sha"] == repository[2]
    assert git.resolve_revision(first, "origin/new-feature") == repository[1]


def test_local_clone_api(client, tmp_path, upstream, repository):
    login(client)
    created = client.post("/api/projects", json={"remote_url": f" {GITHUB} ", "reviewer_id": 2})
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["name"] == "LimingjieNN"
    assert Path(project["repository_path"]) == tmp_path / "clones" / "LimingjieNN"
    assert project["owner_id"] == 1 and project["reviewer_id"] == 2 and project["member_count"] == 2
    pasted = client.post("/api/projects", json={"repository_path": GITHUB + "/blob/main/README.md", "name": " "})
    assert pasted.status_code == 201 and pasted.json()["name"] == "LimingjieNN"
    assert Path(pasted.json()["repository_path"]) == tmp_path / "clones" / "LimingjieNN-2"
    git.git(upstream, "--git-dir=.", "branch", "topic", repository[1])
    route = f"/api/projects/{project['id']}"
    fetched = client.post(f"{route}/git/fetch")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["has_origin"]
    assert ("origin/topic", repository[1]) in {
        (ref["name"], ref["sha"]) for ref in fetched.json()["remote_branches"]
    }
    assert client.put(f"{route}/members", json={"user_id": 3, "access_level": "viewer"}).status_code == 200
    for username in ("review", "other"):
        login(client, username)
        assert client.post(f"{route}/git/fetch").status_code == 403


def test_local_project_validation(client, repository):
    login(client)
    local = {"repository_path": str(repository[0])}
    missing = client.post("/api/projects", json=local)
    assert missing.status_code == 422 and missing.json()["detail"] == "项目名称不能为空。"
    assert client.post("/api/projects", json={"name": "Local", "repository_path": " "}).status_code == 422
    assert client.post("/api/projects", json={"repository_path": "file:///tmp/repo"}).status_code == 422
    project = client.post("/api/projects", json=local | {"name": "Local"}).json()
    assert client.post(f"/api/projects/{project['id']}/git/fetch").status_code == 422


def test_clone_needs_repository_root():
    app = create_app(Settings("sqlite://", ()))
    with app.state.sessions() as db:
        db.add(User(username="dev", role="developer", password_hash=PASSWORDS.hash("testing-password")))
        db.commit()
    with TestClient(app, headers={"X-Requested-With": "ImpactTrace"}) as client, \
            patch.object(git, "clone_repository") as clone:
        login(client)
        result = client.post("/api/projects", json={"remote_url": GITHUB})
        assert result.status_code == 400
        assert result.json()["detail"] == "未配置允许的仓库根目录，无法克隆远端仓库。"
        clone.assert_not_called()


def test_server_clone_api(server_settings, upstream, tmp_path):
    _, app = server_settings
    params = {"remote_url": GITHUB, "owner_id": 1, "reviewer_id": 2, "name": " Team Repo "}
    with create_client(app) as client:
        with patch.object(git, "clone_repository") as clone:
            login(client)
            assert client.post("/api/projects", json=params).status_code == 403
            login(client, "admin")
            for invalid in ({"owner_id": None}, {"owner_id": 2}, {"reviewer_id": 3}):
                assert client.post("/api/projects", json=params | invalid).status_code == 422
            clone.assert_not_called()
        result = client.post("/api/projects", json=params)
        assert result.status_code == 201, result.text
        project = result.json()
        assert project["name"] == "Team Repo" and project["owner_id"] == 1
        assert Path(project["repository_path"]) == tmp_path / "clones" / "Team-Repo"
        login(client)
        assert client.post(f"/api/projects/{project['id']}/git/fetch").status_code == 200


def test_six_digit_student_accounts(client, admin):
    login(client, admin)
    accounts = "/api/admin/users"
    students = []
    for name in ("Student1", "Student2"):
        result = client.post(accounts, json={"username": name, "password": "123456", "role": "user"})
        assert result.status_code == 201
        students.append(result.json())
    student = f"{accounts}/{students[1]['id']}"
    for invalid in ("12345", "      "):
        assert client.post(accounts, json={"username": "bad", "password": invalid, "role": "user"}).status_code == 422
        assert client.patch(student, json={"password": invalid}).status_code == 422
    assert client.patch(student, json={"password": "654321"}).status_code == 200
    assert client.post("/api/auth/login", json={"username": "Student2", "password": "123456"}).status_code == 401
    assert client.patch(student, json={"password": "123456"}).status_code == 200
    for account in students:
        result = client.post("/api/auth/login", json={"username": account["username"], "password": "123456"})
        assert result.status_code == 200
        assert client.get("/api/auth/me").json() == account


def test_server_six_digit_password(server_settings):
    _, app = server_settings
    accounts = "/api/admin/users"
    with create_client(app) as client:
        login(client, "admin")
        user = {"username": "Student1", "role": "user"}
        assert client.post(accounts, json=user | {"password": "12345678"}).status_code == 422
        created = client.post(accounts, json=user | {"password": "123456"})
        assert created.status_code == 201
        route = f"{accounts}/{created.json()['id']}"
        assert client.patch(route, json={"password": "12345678"}).status_code == 422
        assert client.patch(route, json={"password": "654321"}).status_code == 200
        assert client.post("/api/auth/login", json={"username": "Student1", "password": "654321"}).status_code == 200
        assert client.get("/api/auth/me").json() == created.json()
