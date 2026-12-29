from conftest import create_project, login


def test_chat_persistence_user_and_project_isolation(client, repository):
    p1 = create_project(client, repository)
    p1_id = p1["id"]

    # Second project for same user (`dev`) to verify per-project chat isolation
    res_p2 = client.post(
        "/api/projects",
        json={"name": "Demo 2", "repository_path": str(repository[0]), "reviewer_id": None},
    )
    assert res_p2.status_code == 201
    p2_id = res_p2.json()["id"]

    # Empty state initially
    initial = client.get(f"/api/projects/{p1_id}/chats").json()
    assert initial == {"threads": [], "active_thread": None}

    # Blank question rejected cleanly
    assert client.post(f"/api/projects/{p1_id}/chats/messages", json={"question": "   "}).status_code == 422

    # First question auto-creates a thread titled by the question
    turn1 = client.post(
        f"/api/projects/{p1_id}/chats/messages",
        json={"question": "hello 函数返回什么值？", "target_label": "sample.py", "target_path": "sample.py", "target_line": 1},
    )
    assert turn1.status_code == 200
    body1 = turn1.json()
    thread_id = body1["thread"]["id"]
    assert body1["thread"]["message_count"] == 2
    assert "hello" in body1["thread"]["title"]
    assert body1["user_message"]["role"] == "user"
    assert body1["assistant_message"]["role"] == "assistant"
    assert body1["assistant_message"]["meta"]["targetLabel"] == "sample.py"
    assert body1["user_message"]["meta"]["revision"] == repository[2]
    assert body1["assistant_message"]["meta"]["revision"] == repository[2]

    # Follow-up question without naming symbol still resolves in same thread via multi-turn history
    turn2 = client.post(
        f"/api/projects/{p1_id}/chats/messages",
        json={"thread_id": thread_id, "question": "那它后来改成多少了？"},
    )
    assert turn2.status_code == 200
    assert turn2.json()["thread"]["message_count"] == 4

    # Persisted state survives fresh GET /chats and GET /chats/{id}
    listed = client.get(f"/api/projects/{p1_id}/chats").json()
    assert len(listed["threads"]) == 1
    assert listed["active_thread"]["id"] == thread_id
    assert [m["role"] for m in listed["active_thread"]["messages"]] == ["user", "assistant", "user", "assistant"]
    assert all(m["meta"]["revision"] == repository[2] for m in listed["active_thread"]["messages"])
    assert client.get(f"/api/projects/{p1_id}/chats/{thread_id}").json()["message_count"] == 4

    # Explicit new thread creation gets titled when its first message arrives
    created = client.post(f"/api/projects/{p1_id}/chats", json={"title": "新对话"})
    assert created.status_code == 201
    t2_id = created.json()["id"]
    assert created.json()["messages"] == []
    turn_t2 = client.post(
        f"/api/projects/{p1_id}/chats/messages",
        json={"thread_id": t2_id, "question": "中文.py 里写了什么？"},
    )
    assert turn_t2.status_code == 200
    assert "中文.py" in turn_t2.json()["thread"]["title"]

    # Same user (`dev`) on Project 2 is completely isolated from Project 1 threads
    assert client.get(f"/api/projects/{p2_id}/chats").json() == {"threads": [], "active_thread": None}
    assert client.get(f"/api/projects/{p2_id}/chats/{thread_id}").status_code == 404

    # Different user (`review`) on SAME Project 1 is strictly isolated from `dev`'s chats
    login(client, "review")
    assert client.get(f"/api/projects/{p1_id}/chats").json() == {"threads": [], "active_thread": None}
    assert client.get(f"/api/projects/{p1_id}/chats/{thread_id}").status_code == 404
    assert client.delete(f"/api/projects/{p1_id}/chats/{thread_id}").status_code == 404
    assert client.post(
        f"/api/projects/{p1_id}/chats/messages",
        json={"thread_id": thread_id, "question": "越权提问"},
    ).status_code == 404
    # `review` can maintain their own private chat on Project 1
    rev_turn = client.post(f"/api/projects/{p1_id}/chats/messages", json={"question": "审核视角看 sample.py"})
    assert rev_turn.status_code == 200
    assert len(client.get(f"/api/projects/{p1_id}/chats").json()["threads"]) == 1

    # Owner (`dev`) deletes one of their threads cleanly
    login(client, "dev")
    assert client.delete(f"/api/projects/{p1_id}/chats/{t2_id}").status_code == 204
    remaining = client.get(f"/api/projects/{p1_id}/chats").json()["threads"]
    assert [t["id"] for t in remaining] == [thread_id]


def test_chat_message_with_active_model_budget_does_not_lock_sqlite(tmp_path, repository):
    import json
    from unittest.mock import patch
    import httpx
    from fastapi.testclient import TestClient
    from app import llm_service
    from app.config import Settings
    from app.main import create_app
    from app.models import ModelBudget, User
    from app.openai_budget import MODEL
    from app.security import PASSWORDS, token_digest

    settings = Settings(f"sqlite:///{tmp_path / 'chat_budget.db'}", (tmp_path,), frontend_dist=tmp_path / "no-build")
    app = create_app(settings)
    api_key = "sk-budget-test"
    with app.state.sessions() as db:
        db.add(User(username="dev", password_hash=PASSWORDS.hash("testing-password"), role="user"))
        db.add(ModelBudget(key_digest=token_digest(api_key), limit_microusd=10_000_000))
        llm_service.save_llm_config(db, settings, "openai_compatible", "https://api.openai.com/v1", MODEL, api_key)

    with TestClient(app, headers={"X-Requested-With": "ImpactTrace"}) as client:
        assert client.post("/api/auth/login", json={"username": "dev", "password": "testing-password"}).status_code == 200
        project_id = client.post(
            "/api/projects",
            json={"name": "BudgetRepo", "repository_path": str(repository[0]), "reviewer_id": None},
        ).json()["id"]

        fake_resp = httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps({
                    "answer": "sample.py 中的 hello 函数返回版本号 2。",
                    "keyPoints": ["返回值为 2"],
                    "anchors": [{"path": "sample.py", "line": 1, "end": 2, "label": "hello"}],
                }, ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 200, "completion_tokens": 40, "prompt_tokens_details": {"cached_tokens": 0}},
            },
        )
        with patch("app.llm_service.httpx.post", return_value=fake_resp) as post:
            r1 = client.post(
                f"/api/projects/{project_id}/chats/messages",
                json={"question": "sample.py 干嘛的？"},
            )
            assert r1.status_code == 200, r1.text
            thread_id = r1.json()["thread"]["id"]
            assert r1.json()["assistant_message"]["meta"]["mode"] == "llm"

            created = client.post(f"/api/projects/{project_id}/chats", json={"title": "新对话"}).json()
            r2 = client.post(
                f"/api/projects/{project_id}/chats/messages",
                json={"thread_id": created["id"], "question": "再解释一遍？"},
            )
            assert r2.status_code == 200, r2.text
            assert post.call_count == 2
            assert thread_id != created["id"]

