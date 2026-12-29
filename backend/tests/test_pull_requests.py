from app import git_service as git

from conftest import create_project, login


def test_pull_request_freezes_merge_base_files_and_review(client, repository):
    repo, _, _ = repository
    (repo / "logic").mkdir()
    (repo / "service").mkdir()
    (repo / "logic" / "rules.py").write_text("def evaluate():\n    return 1\n", encoding="utf-8")
    (repo / "service" / "orders.py").write_text(
        "from logic.rules import evaluate\n\ndef order():\n    return evaluate()\n", encoding="utf-8",
    )
    (repo / "old name.md").write_text("Documentation\n", encoding="utf-8")
    (repo / "before.txt").write_text("A regular file\n", encoding="utf-8")
    git.git(repo, "add", ".")
    git.git(repo, "commit", "-qm", "Add feature starting point")
    ancestor = git.resolve_revision(repo, "HEAD")
    git.git(repo, "branch", "target")
    git.git(repo, "switch", "-qc", "feature")
    (repo / "logic" / "rules.py").unlink()
    (repo / "blob.bin").write_bytes(b"a\0c")
    (repo / "settings.toml").write_text("enabled = true\n", encoding="utf-8")
    (repo / "added long.txt").write_text("x" * (git.MAX_PR_DIFF_CHARS + 100) + "\nlast\n", encoding="utf-8")
    git.git(repo, "mv", "old name.md", "新文件.md")
    git.git(repo, "add", "-A")
    link_blob = git.git(repo, "hash-object", "-w", "settings.toml").decode().strip()
    git.git(repo, "update-index", "--cacheinfo", f"120000,{link_blob},before.txt")
    git.git(repo, "commit", "-qm", "Stop evaluating old rules")
    head = git.resolve_revision(repo, "HEAD")
    git.git(repo, "restore", "--worktree", "before.txt")
    git.git(repo, "switch", "-q", "target")
    (repo / "target-only.txt").write_text("Target-only change\n", encoding="utf-8")
    git.git(repo, "add", "target-only.txt")
    git.git(repo, "commit", "-qm", "Advance target branch")
    target_tip = git.resolve_revision(repo, "target")

    project = create_project(client, repository)
    url = f"/api/projects/{project['id']}/analyses"
    payload = {"task_type": "pull_request", "title": "Remove obsolete rule", "user_prompt": "Review old callers",
               "base_ref": "target", "head_ref": "feature", "use_llm": True}
    login(client, "other")
    assert client.post(url, json=payload).status_code == 404
    login(client)
    response = client.post(url, json=payload)
    assert response.status_code == 201, response.json()
    pr = response.json()
    assert (pr["base_ref"], pr["head_ref"], pr["base_sha"], pr["head_sha"], pr["base_tip_sha"]) == (
        "target", "feature", ancestor, head, target_tip,
    )
    assert pr["llm_status"] == "not_configured"
    assert pr["user_prompt"] == "Review old callers"
    files = {change["path"]: change for change in pr["result"]["fileChanges"]}
    assert set(files) == {"before.txt", "blob.bin", "settings.toml", "logic/rules.py", "新文件.md", "added long.txt"}
    assert "deleted file mode 100644" in files["before.txt"]["diff"]
    assert "new file mode 120000" in files["before.txt"]["diff"]
    assert files["blob.bin"]["binary"] is True
    assert files["settings.toml"]["status"] == "added"
    assert "+enabled = true" in files["settings.toml"]["diff"]
    assert files["settings.toml"]["diffTruncated"] is False
    assert files["settings.toml"]["changedHeadLines"] == [1]
    assert files["added long.txt"]["diffTruncated"] is True
    assert files["added long.txt"]["changedHeadLines"] == [1, 2]
    assert files["blob.bin"]["changedHeadLines"] == files["logic/rules.py"]["changedHeadLines"] == []
    assert files["新文件.md"]["status"] == "renamed"
    assert files["新文件.md"]["oldPath"] == "old name.md"
    assert files["logic/rules.py"]["status"] == "deleted"
    assert "-    return 1" in files["logic/rules.py"]["diff"]
    assert pr["diagnostics"]["changedFileCount"] == len(files)
    modules = {module["moduleId"]: module for module in pr["result"]["architectureImpact"]}
    assert set(modules) == {"logic.rules", "service.orders"}
    assert modules["logic.rules"]["files"] == ["logic/rules.py"]
    caller, = modules["service.orders"]["callers"]
    assert caller["anchor"]["path"] == "service/orders.py"
    assert caller["anchor"]["revision"] == "base"
    base_topology = client.get(url.removesuffix("/analyses") + f"/topology?revision={ancestor}").json()
    changed_sub, = base_topology["l2"]["logic"]["nodes"]
    affected_sub, = base_topology["l2"]["service"]["nodes"]
    assert pr["result"]["impactTopology"] == {
        "changedL1": ["logic"], "affectedL1": ["service"],
        "changedL2": [changed_sub["id"]], "affectedL2": [affected_sub["id"]],
        "changedFiles": sorted(files),
    }

    git.git(repo, "branch", "-f", "feature", "target")
    detail_url = f"{url}/{pr['id']}"
    review = {"verdict": "approved", "comment": "Checked the caller", "test_notes": "Static review only"}
    denied = client.post(f"{detail_url}/reviews", json=review)
    assert denied.status_code == 403 and "审核者" in denied.json()["detail"]
    login(client, "review")
    assert client.post(f"{detail_url}/reviews", json=review).status_code == 201
    detail = client.get(detail_url).json()
    assert detail["result"]["fileChanges"] == pr["result"]["fileChanges"]
    assert detail["head_sha"] == head
    item, = client.get(url).json()
    assert item["base_tip_sha"] == target_tip
    assert item["latest_verdict"] == "approved"
    reviewer_pr = client.post(url, json=payload | {"head_ref": head})
    assert reviewer_pr.status_code == 403


def test_pull_request_allows_single_member_review_and_validates_git_refs(client, repository, admin):
    repo, base, head = repository
    login(client, "other")
    project = client.post("/api/projects", json={"name": "Solo", "repository_path": str(repo)}).json()
    url = f"/api/projects/{project['id']}/analyses"
    payload = {"task_type": "pull_request", "title": "Update", "base_ref": base, "head_ref": head}
    response = client.post(url, json=payload)
    assert response.status_code == 201
    review = {"verdict": "approved", "comment": "Checked the change", "test_notes": "Static review only"}
    assert client.post(f"{url}/{response.json()['id']}/reviews", json=review).status_code == 201
    assert client.get(url).json()[0]["latest_verdict"] == "approved"
    login(client, admin)
    admin_pr = client.post(url, json=payload)
    assert admin_pr.status_code == 201
    assert client.post(f"{url}/{admin_pr.json()['id']}/reviews", json=review).status_code == 201

    project = create_project(client, repository)
    url = f"/api/projects/{project['id']}/analyses"
    for change in ({"base_ref": "WORKTREE"}, {"head_ref": "WORKTREE"}, {"base_ref": head},
                   {"head_ref": "missing-branch"}):
        assert client.post(url, json={**payload, **change}).status_code == 422
    assert client.post(url, json={"task_type": "pull_request", "title": "Update"}).status_code == 422
    git.git(repo, "commit", "--allow-empty", "-qm", "No files changed")
    response = client.post(url, json={**payload, "base_ref": head, "head_ref": "HEAD"})
    assert response.status_code == 422
    assert "没有文件改动" in response.json()["detail"]
    git.git(repo, "switch", "-q", "--orphan", "unrelated")
    (repo / "unrelated.txt").write_text("Unrelated\n", encoding="utf-8")
    git.git(repo, "add", "unrelated.txt")
    git.git(repo, "commit", "-qm", "Unrelated history")
    response = client.post(url, json={**payload, "head_ref": "unrelated"})
    assert response.status_code == 422
    assert "没有共同" in response.json()["detail"]
    assert client.get(url).json() == []
