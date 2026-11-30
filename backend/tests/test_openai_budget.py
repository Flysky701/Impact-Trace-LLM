from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app import llm_service
from app.config import Settings
from app.main import create_app
from app.models import ModelBudget, User
from app.openai_budget import BudgetError, MAX_OUTPUT_TOKENS, MODEL, cost_microusd, reported_cost
from app.security import PASSWORDS, token_digest


def test_budget_survives_timeout_restart_and_concurrent_requests(tmp_path):
    settings = Settings(f"sqlite:///{tmp_path / 'local.db'}", (tmp_path,))
    app = create_app(settings)
    digest = token_digest("mock-key")
    hold = cost_microusd(2050, MAX_OUTPUT_TOKENS)
    with app.state.sessions() as db:
        db.add(User(username="admin", role="admin", password_hash=PASSWORDS.hash("test")))
        db.add(ModelBudget(key_digest=digest, limit_microusd=hold))
        llm_service.save_llm_config(db, settings, "openai_compatible", "https://api.openai.com/v1", MODEL, "mock-key")
        cfg = llm_service.get_llm_config(db, settings)

    with patch("app.llm_service.httpx.post", side_effect=httpx.ReadTimeout("timeout")) as post:
        with pytest.raises(llm_service.LLMError, match="超时"):
            llm_service.call_llm(cfg, "s", "u")
        body = post.call_args.kwargs["json"]
        assert body["model"] == MODEL and body["service_tier"] == "default"
        assert body["max_completion_tokens"] == MAX_OUTPUT_TOKENS and "temperature" not in body

    restarted = create_app(settings)
    with TestClient(restarted, headers={"X-Requested-With": "ImpactTrace"}) as client:
        assert client.post("/api/auth/login", json={"username": "admin", "password": "test"}).status_code == 200
        with patch("app.llm_service.httpx.post") as post:
            for model, error in ((MODEL, "余额不足"), ("gpt-4o-mini", "限额密钥")):
                response = client.post("/api/settings/llm/test", json={"base_url": cfg["base_url"], "model": model})
                assert response.status_code == 422 and error in response.json()["detail"]
            post.assert_not_called()
    with restarted.state.sessions.begin() as db:
        assert db.get(ModelBudget, digest).used_microusd == hold
        db.get(ModelBudget, digest).limit_microusd += hold
        budget = llm_service.get_llm_config(db, settings)["budget"]

    def attempt(_):
        try:
            return budget.reserve("s", "u")
        except BudgetError:
            return 0

    with ThreadPoolExecutor(max_workers=3) as pool:
        assert sorted(pool.map(attempt, range(3))) == [0, 0, hold]
    response = httpx.Response(200, json={"usage": {"prompt_tokens": 1000, "completion_tokens": 50,
                              "prompt_tokens_details": {"cached_tokens": 100, "cache_write_tokens": 0}}})
    budget.settle(hold, response)
    with restarted.state.sessions() as db:
        assert db.get(ModelBudget, digest).used_microusd == hold + 2310


def test_budget_accounts_for_cache_writes_and_long_context():
    usage = {"prompt_tokens": 300_000, "completion_tokens": 100, "prompt_tokens_details": {
        "cached_tokens": 10_000, "cache_write_tokens": 40_000, "cache_write_tokens_details": {"ttl_30m_tokens": 30_000},
    }}
    assert reported_cost({"usage": usage}) == 1_253_500
    assert reported_cost({"usage": {}}) is None
