import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import pytest

from app import git_service
from app.git_service import RepositoryError, git, history, repository_path, resolve_revision, source, tree


def test_git_reads_versions_without_changing_worktree(repository, tmp_path):
    repo, base, head = repository
    before = (repo / "sample.py").read_text()
    assert repository_path(repo, (tmp_path,)) == repo
    assert resolve_revision(repo, "HEAD~1") == base
    assert history(repo, base)["total"] == 1
    assert tree(repo, head)["truncated"] is False
    assert source(repo, base, "中文.py")["content"] == "message = '你好'\n"
    assert (repo / "sample.py").read_text() == before


@pytest.mark.parametrize("revision", ["--help", "HEAD:sample.py", "HEAD;whoami", "", "a" * 201])
def test_bad_revision_rejected(repository, revision):
    with pytest.raises(RepositoryError):
        resolve_revision(repository[0], revision)


def test_path_and_git_failures(repository, tmp_path):
    repo = repository[0]
    sub = repo / "sub"
    sub.mkdir()
    with pytest.raises(RepositoryError, match="根目录"):
        repository_path(sub, (tmp_path,))
    with pytest.raises(RepositoryError):
        repository_path(tmp_path, (tmp_path,))
    for name in ("", "a\\b", "a\0b"):
        with pytest.raises(RepositoryError):
            source(repo, "HEAD", name)
    for error in (OSError(), subprocess.TimeoutExpired("git", 15)):
        with patch("app.git_service.subprocess.run", side_effect=error), pytest.raises(RepositoryError, match="超时"):
            git(repo, "log")


def test_tree_excludes_symlinks_and_limits_files(repository):
    listing = b"120000 blob a\tlink\0" + b"".join(
        f"100644 blob {i:040x}\tfile{i}.py\0".encode() for i in range(1001)
    )
    with patch("app.git_service.resolve_revision", return_value="a" * 40), patch("app.git_service.git", return_value=listing):
        result = tree(repository[0], "HEAD")
        assert result["truncated"] and len(result["files"]) == 1000
        with pytest.raises(RepositoryError):
            source(repository[0], "HEAD", "link")


def test_commit_detail_disables_external_diff_and_textconv(repository):
    repo, _, head = repository
    git(repo, "config", "diff.external", "missing-external-tool")
    git(repo, "config", "diff.custom.textconv", "missing-converter")
    (repo / ".git/info/attributes").write_text("*.py diff=custom\n", encoding="utf-8")
    with patch.object(git_service, "git", wraps=git) as commands:
        detail = git_service.commit_detail(repo, head)
    assert "+    return 2" in detail["files"][0]["diff"]
    calls = [c.args for c in commands.call_args_list if c.args[1] in ("show", "diff-tree")]
    assert {args[1] for args in calls} == {"show", "diff-tree"}
    assert all("--no-ext-diff" in args and "--no-textconv" in args for args in calls)


def test_commit_ignores_real_pre_commit_hook(repository):
    repo = repository[0]
    hook = repo / ".git/hooks/pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_bytes(b"#!/bin/sh\necho triggered > hook-ran\nexit 1\n")
    hook.chmod(0o755)
    git(repo, "config", "core.hooksPath", hook.parent.as_posix())
    (repo / "sample.py").write_bytes(b"answer = 42\n")
    git_service.stage_files(repo, ["sample.py"])
    detail = git_service.create_commit(repo, "safe commit")
    assert not (repo / "hook-ran").exists()
    assert detail["sha"] == resolve_revision(repo, "HEAD")
    assert detail["subject"] == "safe commit"


def test_repository_write_lock_includes_head_read_and_is_path_local(tmp_path, monkeypatch):
    repo, other = tmp_path / "one", tmp_path / "two"
    repo.mkdir()
    other.mkdir()
    reading, release, attempting, staged = Event(), Event(), Event(), Event()

    def read_head(path, revision):
        reading.set()
        assert release.wait(5)
        return {"sha": "new"}

    def write(path, *args, **kwargs):
        if args[0] == "add" and path.resolve() == repo:
            staged.set()
        return subprocess.CompletedProcess(args, 1)

    def stage_alias():
        attempting.set()
        return git_service.stage_files(other / ".." / "one", all_changes=True)

    monkeypatch.setattr(git_service, "git", write)
    monkeypatch.setattr(git_service, "commit_detail", read_head)
    monkeypatch.setattr(git_service, "worktree_status", lambda path: path)
    with ThreadPoolExecutor(max_workers=3) as pool:
        commit = pool.submit(git_service.create_commit, repo, "test")
        try:
            assert reading.wait(3)
            stage = pool.submit(stage_alias)
            assert attempting.wait(3)
            independent = pool.submit(git_service.unstage_files, other, all_changes=True)
            assert independent.result(timeout=3) == other
            assert not staged.wait(0.1)
        finally:
            release.set()
        assert commit.result() == {"sha": "new"}
        assert stage.result().resolve() == repo and staged.is_set()
