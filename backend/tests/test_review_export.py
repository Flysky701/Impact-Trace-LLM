import csv
import io
from datetime import datetime, timedelta

from conftest import create_project, login

from app.models import AnalysisTask, ReviewRecord

BASE = datetime(2026, 5, 10, 9, 0, 0)


def seed_reviews(app, client, repository, rows):
    project = create_project(client, repository)
    with app.state.sessions() as db:
        task = AnalysisTask(
            project_id=project["id"], created_by=1, task_type="pull_request", title="导出样例",
            user_prompt="", raw_log="", base_ref="main", head_ref="feature",
            base_sha="a" * 40, head_sha="b" * 40, status="completed",
            llm_status="not_requested", result_json="{}", created_at=1,
        )
        db.add(task)
        db.flush()
        for offset, comment in rows:
            db.add(ReviewRecord(task_id=task.id, author_id=1, verdict="approved",
                                comment=comment, test_status="passed", test_notes="已跑完用例",
                                created_at=int((BASE + timedelta(days=offset)).timestamp())))
        db.commit()
    return project["id"]


def export(client, project_id, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return client.get(f"/api/projects/{project_id}/reviews/export?{query}")


def test_export_filters_by_range_and_fields(client, app, repository):
    project_id = seed_reviews(app, client, repository, [(0, "第一天"), (1, "第二天"), (3, "第四天")])
    result = export(client, project_id, start="2026-05-10", end="2026-05-11", fields="id,verdict")
    assert result.status_code == 200
    assert result.headers["x-total-count"] == "2"
    assert result.headers["x-result-count"] == "2"
    assert result.text.startswith("\ufeff")
    body = result.text.lstrip("\ufeff")
    assert body.splitlines()[0] == "id,verdict"
    assert len(body.strip().splitlines()) == 3


def test_export_rejects_bad_range_and_unknown_field(client, app, repository):
    project_id = seed_reviews(app, client, repository, [(0, "记录")])
    reversed_range = export(client, project_id, start="2026-05-12", end="2026-05-10")
    assert reversed_range.status_code == 422
    assert "start" in reversed_range.json()["detail"]

    bad_format = export(client, project_id, start="2026/05/10", end="2026-05-11")
    assert bad_format.status_code == 422
    assert "start" in bad_format.json()["detail"]

    unknown = export(client, project_id, start="2026-05-10", end="2026-05-11", fields="id,secret")
    assert unknown.status_code == 422
    assert "fields" in unknown.json()["detail"]


def test_export_empty_range_returns_header_only(client, app, repository):
    project_id = seed_reviews(app, client, repository, [(0, "记录")])
    result = export(client, project_id, start="2027-01-01", end="2027-01-31")
    assert result.status_code == 200
    assert result.headers["x-result-count"] == "0"
    body = result.text.lstrip("\ufeff").strip().splitlines()
    assert len(body) == 1 and body[0].startswith("id,task_id,author")


def test_export_pagination_bounds_and_second_page(client, app, repository):
    project_id = seed_reviews(app, client, repository, [(0, "a"), (1, "b"), (2, "c")])
    too_large = export(client, project_id, start="2026-05-01", end="2026-05-31", page_size=201)
    assert too_large.status_code == 422
    zero_page = export(client, project_id, start="2026-05-01", end="2026-05-31", page=0)
    assert zero_page.status_code == 422

    second = export(client, project_id, start="2026-05-01", end="2026-05-31", page=2, page_size=1)
    assert second.status_code == 200
    assert second.headers["x-total-count"] == "3"
    assert second.headers["x-result-count"] == "1"
    rows = list(csv.DictReader(io.StringIO(second.text.lstrip("\ufeff"))))
    assert [row["comment"] for row in rows] == ["b"]


def test_export_csv_escapes_commas_quotes_and_newlines(client, app, repository):
    tricky = '包含,逗号与"引号"\n以及换行'
    project_id = seed_reviews(app, client, repository, [(0, tricky)])
    result = export(client, project_id, start="2026-05-10", end="2026-05-10")
    rows = list(csv.DictReader(io.StringIO(result.text.lstrip("\ufeff"))))
    assert rows[0]["comment"] == tricky


def test_export_neutralizes_formula_like_cells(client, app, repository):
    project_id = seed_reviews(app, client, repository, [(0, "=SUM(A1:A9)")])
    result = export(client, project_id, start="2026-05-10", end="2026-05-10")
    rows = list(csv.DictReader(io.StringIO(result.text.lstrip("\ufeff"))))
    assert rows[0]["comment"] == "'=SUM(A1:A9)"


def test_export_deduplicates_fields(client, app, repository):
    project_id = seed_reviews(app, client, repository, [(0, "记录")])
    result = export(client, project_id, start="2026-05-10", end="2026-05-11", fields="id,verdict,id")
    assert result.status_code == 200
    assert result.text.lstrip("\ufeff").splitlines()[0] == "id,verdict"


def test_export_requires_project_membership(client, app, repository):
    project_id = seed_reviews(app, client, repository, [(0, "记录")])
    login(client, "other")
    result = export(client, project_id, start="2026-05-10", end="2026-05-11")
    assert result.status_code == 404
