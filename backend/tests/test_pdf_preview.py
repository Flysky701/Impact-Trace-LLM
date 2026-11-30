import subprocess

from app import git_service
from conftest import create_project, login


def test_project_pdf_preview_preserves_binary_and_revision_and_checks_access(client, repository, monkeypatch):
    root, _, _ = repository
    pdf = root / "说明.PDF"
    committed = b"%PDF-1.7\ncommit\x00\xff"
    working = b"%PDF-1.7\nworking\x00\xfe"
    pdf.write_bytes(committed)
    (root / "fake.pdf").write_text("<h1>This is HTML</h1>", encoding="utf-8")
    (root / "big.pdf").write_bytes(b"%PDF-1.7" + b" " * 64)
    subprocess.run(["git", "-C", str(root), "add", "--", pdf.name, "fake.pdf", "big.pdf"], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-qm", "Add documents"], check=True)
    revision = git_service.resolve_revision(root, "HEAD")
    pdf.write_bytes(working)
    project = create_project(client, repository)
    route = f"/api/projects/{project['id']}/source/pdf"
    source_route = f"/api/projects/{project['id']}/source"
    (root / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (root / "ignored.txt").write_text("ignored fixture", encoding="utf-8")
    (root / "visible [x].txt").write_text("visible untracked fixture", encoding="utf-8")
    ignored = client.get(source_route, params={"revision": "WORKTREE", "file": "ignored.txt"})
    assert ignored.status_code == 422 and "ignored fixture" not in ignored.text
    visible = client.get(source_route, params={"revision": "WORKTREE", "file": "visible [x].txt"})
    assert visible.json()["content"] == "visible untracked fixture"

    for version, content in ((revision, committed), ("WORKTREE", working)):
        response = client.get(route, params={"revision": version, "file": pdf.name})
        assert response.status_code == 200 and response.content == content
        assert response.headers["content-type"] == "application/pdf"
        assert response.headers["content-disposition"].startswith("attachment;")
        assert response.headers["x-content-type-options"] == "nosniff"

    for filename in ("fake.pdf", "sample.py", "../outside.pdf", ".git/outside.pdf"):
        assert client.get(route, params={"revision": revision, "file": filename}).status_code == 422
    monkeypatch.setattr(git_service, "MAX_PDF_BYTES", 32)
    for version in (revision, "WORKTREE"):
        response = client.get(route, params={"revision": version, "file": "big.pdf"})
        assert response.status_code == 422 and "16 MiB" in response.json()["detail"]
    login(client, "review")
    assert client.get(route, params={"revision": revision, "file": pdf.name}).status_code == 200
    login(client, "other")
    assert client.get(route, params={"revision": revision, "file": pdf.name}).status_code == 404
