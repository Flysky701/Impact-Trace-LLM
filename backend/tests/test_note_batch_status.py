import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.config import Settings
from app.main import NoteBatchStatus, create_app
from app.models import MaintenanceNote, Project, ProjectMember, User


@pytest.fixture
def batch(tmp_path):
    instance = create_app(Settings(f"sqlite:///{tmp_path / 'batch.db'}", (tmp_path,)))
    route = next(route for route in instance.routes if route.path.endswith("/notes/batch-status"))
    with instance.state.sessions() as db:
        db.add_all([
            User(id=1, username="owner", password_hash="", role="developer"),
            User(id=2, username="viewer", password_hash="", role="user"),
        ])
        db.flush()
        db.add_all([
            Project(id=1, name="One", owner_id=1, repository_path=str(tmp_path / "one"), created_at=1),
            Project(id=2, name="Two", owner_id=1, repository_path=str(tmp_path / "two"), created_at=1),
        ])
        db.flush()
        db.add(ProjectMember(project_id=1, user_id=2, access_level="viewer"))
        for note_id, project_id in ((1, 1), (2, 1), (3, 2)):
            db.add(MaintenanceNote(
                id=note_id, project_id=project_id, author_id=1, title=f"Note {note_id}",
                target_key="module", target_label="Module", content="Test note", created_at=1,
            ))
        db.commit()
    return route, instance.state.sessions


def change(batch, ids, resolved=True):
    route, sessions = batch
    with sessions() as db:
        return route.endpoint(NoteBatchStatus(note_ids=ids, resolved=resolved), project=db.get(Project, 1), db=db)


def statuses(batch):
    with batch[1]() as db:
        return [db.get(MaintenanceNote, i).resolved for i in (1, 2, 3)]


def test_batch_closes_and_reopens_only_matching_notes(batch):
    assert change(batch, [2, 1]) == {"note_ids": [2, 1], "resolved": True, "updated_count": 2}
    assert statuses(batch) == [1, 1, 0]
    assert change(batch, [1], False)["resolved"] is False
    assert statuses(batch) == [0, 1, 0]


@pytest.mark.parametrize("invalid_id", [3, 999])
def test_batch_rejects_missing_or_foreign_note_without_partial_write(batch, invalid_id):
    with pytest.raises(HTTPException) as error:
        change(batch, [1, invalid_id])
    assert error.value.status_code == 404
    assert statuses(batch) == [0, 0, 0]


def test_batch_deduplicates_in_input_order_and_can_be_repeated(batch):
    expected = {"note_ids": [2, 1], "resolved": True, "updated_count": 2}
    assert change(batch, [2, 1, 2]) == expected
    assert change(batch, [2, 1, 2]) == expected
    assert statuses(batch) == [1, 1, 0]


@pytest.mark.parametrize("bad_ids", [[], [False], [0], [-1], ["1"], [2**63], list(range(1, 102))])
def test_batch_rejects_out_of_range_or_non_integer_ids(bad_ids):
    with pytest.raises(ValidationError):
        NoteBatchStatus(note_ids=bad_ids, resolved=True)


def test_batch_requires_a_real_boolean():
    with pytest.raises(ValidationError):
        NoteBatchStatus(note_ids=[1], resolved="false")


def test_batch_route_uses_project_contributor_permission(batch):
    route, sessions = batch
    authorize = next(dep.call for dep in route.dependant.dependencies if dep.name == "_")
    with sessions() as db:
        project = db.get(Project, 1)
        assert authorize(project, db.get(User, 1), db).id == 1
        with pytest.raises(HTTPException) as error:
            authorize(project, db.get(User, 2), db)
        assert error.value.status_code == 403
