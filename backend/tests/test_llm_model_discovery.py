from unittest.mock import patch

import httpx
import pytest

from app import llm_service
from conftest import login


@pytest.mark.parametrize("provider, endpoint, header, pages, params, expected", [
    (
        "openai_compatible", "/compatible-mode/v1/chat/completions", "Authorization",
        [{"data": [{"id": "chat-a", "name": "Chat A"}, {"id": "chat-a"}, {"id": "chat-b"}]}],
        [{}],
        [{"id": "chat-a", "label": "Chat A"}, {"id": "chat-b", "label": "chat-b"}],
    ),
    (
        "gemini", "/v1beta", "x-goog-api-key",
        [
            {"models": [{"name": "models/embed", "supportedGenerationMethods": ["embedContent"]}], "nextPageToken": "next"},
            {"models": [{"name": "models/gemini-chat", "displayName": "Gemini Chat", "supportedGenerationMethods": ["generateContent"]}]},
        ],
        [{"pageSize": 100}, {"pageSize": 100, "pageToken": "next"}],
        [{"id": "gemini-chat", "label": "Gemini Chat"}],
    ),
    (
        "anthropic", "/v1/messages", "x-api-key",
        [
            {"data": [{"id": "claude-a", "display_name": "Claude A"}], "has_more": True, "last_id": "claude-a"},
            {"data": [{"id": "claude-b"}], "has_more": False},
        ],
        [{"limit": 100}, {"limit": 100, "after_id": "claude-a"}],
        [{"id": "claude-a", "label": "Claude A"}, {"id": "claude-b", "label": "claude-b"}],
    ),
])
def test_model_discovery_protocols(provider, endpoint, header, pages, params, expected):
    base = f"https://provider.invalid{endpoint}"
    with patch("app.llm_service.httpx.Client") as client_class:
        get = client_class.return_value.__enter__.return_value.get
        get.side_effect = [httpx.Response(200, json=payload) for payload in pages]
        assert llm_service.list_models({"provider": provider, "base_url": base, "api_key": "fake-key"}) == expected

    expected_url = "https://provider.invalid" + (
        "/compatible-mode/v1/models" if provider == "openai_compatible"
        else "/v1beta/models" if provider == "gemini" else "/v1/models"
    )
    assert [call.args[0] for call in get.call_args_list] == [expected_url] * len(pages)
    assert [call.kwargs["params"] for call in get.call_args_list] == params
    expected_header = "Bearer fake-key" if provider == "openai_compatible" else "fake-key"
    assert get.call_args.kwargs["headers"][header] == expected_header
    assert client_class.call_args.kwargs["follow_redirects"] is False


def test_discovery_uses_documented_deepseek_root_for_existing_preset():
    cfg = {"provider": "openai_compatible", "base_url": "https://api.deepseek.com/v1", "api_key": "fake-key"}
    with patch("app.llm_service.httpx.Client") as client_class:
        get = client_class.return_value.__enter__.return_value.get
        get.return_value = httpx.Response(200, json={"data": []})
        assert llm_service.list_models(cfg) == []
    assert get.call_args.args[0] == "https://api.deepseek.com/models"


def test_model_list_and_test_do_not_forward_saved_key_to_other_services(client, admin):
    login(client, admin)
    root = "/api/settings/llm"
    saved = {
        "provider": "openai_compatible", "base_url": "https://provider.invalid/v1",
        "model": "saved-model", "api_key": "fake-saved-key",
    }
    before = client.put(root, json=saved).json()
    with patch("app.llm_service.list_models", return_value=[{"id": "listed", "label": "Listed"}]) as models:
        same = {"provider": "openai_compatible", "base_url": "https://provider.invalid/v1/chat/completions"}
        assert client.post(f"{root}/models", json=same).json()["models"][0]["id"] == "listed"
        assert models.call_args.args[0]["api_key"] == "fake-saved-key"
        assert "model" not in models.call_args.args[0]

        for changed in [
            {**same, "base_url": "https://other.invalid/v1"},
            {**same, "base_url": "https://provider.invalid/other/v1"},
            {"provider": "anthropic", "base_url": "https://provider.invalid/v1"},
        ]:
            assert client.post(f"{root}/models", json=changed).status_code == 200
            assert models.call_args.args[0]["api_key"] == ""
            update = {**changed, "model": "other-model"}
            assert client.put(root, json=update).status_code == 422
            with patch("app.llm_service.httpx.post") as generation:
                assert client.post(f"{root}/test", json=update).status_code == 422
                generation.assert_not_called()

    assert client.get(root).json() == before
    login(client, "review")
    assert client.get("/api/ai/status").json() == {
        "configured": True, "model": "saved-model", "can_configure": False,
    }
    assert client.get(root).status_code == 403
    assert client.put(root, json=saved).status_code == 403
    assert client.post(f"{root}/test", json=saved).status_code == 403
    assert client.post(f"{root}/models", json=same).status_code == 403
    for actor in ("dev", "other"):
        login(client, actor)
        assert client.get("/api/ai/status").json()["can_configure"] is True
        assert client.get(root).json() == before
        assert client.put(root, json=saved).status_code == 200
        with patch("app.llm_service.test_connection", return_value={"ok": True}), \
                patch("app.llm_service.list_models", return_value=[]):
            assert client.post(f"{root}/test", json=saved).status_code == 200
            assert client.post(f"{root}/models", json=same).status_code == 200


def test_model_list_reports_errors_without_returning_provider_response(client, admin):
    login(client, admin)
    with patch("app.llm_service.httpx.Client") as client_class:
        get = client_class.return_value.__enter__.return_value.get
        get.return_value = httpx.Response(302, headers={"Location": "https://other.invalid"}, text="fake-secret")
        root = "/api/settings/llm"
        before = client.get(root).json()
        response = client.post(f"{root}/models", json={
            "base_url": "https://provider.invalid",
            "api_key": "fake-secret",
        })
        assert response.status_code == 422
        assert "302" in response.text
        assert "fake-secret" not in response.text
        assert client.get(root).json() == before
        get.assert_called_once()
