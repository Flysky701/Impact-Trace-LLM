import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.bootstrap import DEMO_PASSWORD, bootstrap, create_user
from app.config import Settings
from app.main import create_app
from app.models import User


def test_server_environment_requires_public_origin_and_uses_isolated_defaults(tmp_path, monkeypatch):
    import app.config

    monkeypatch.setattr(app.config, "ROOT", tmp_path)
    monkeypatch.setenv("IMPACT_MODE", "server")
    for key in ("IMPACT_PUBLIC_URL", "IMPACT_DATABASE_URL", "IMPACT_REPOSITORY_ROOTS", "IMPACT_SECURE_COOKIES"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ValueError, match="IMPACT_PUBLIC_URL"):
        Settings.from_env()
    for invalid in ("ftp://intranet", "https://intranet/subpath", "https://user@intranet",
                    "https://intranet?x=y", "https://intranet:0", "https://intranet https://other"):
        monkeypatch.setenv("IMPACT_PUBLIC_URL", invalid)
        with pytest.raises(ValueError, match="IMPACT_PUBLIC_URL"):
            Settings.from_env()
    monkeypatch.setenv("IMPACT_PUBLIC_URL", "https://Office.Internal:8443/")
    settings = Settings.from_env()
    assert settings.public_url == "https://office.internal:8443"
    assert settings.secure_cookies
    assert settings.database_url == f"sqlite:///{tmp_path / 'data/server/impacttrace.db'}"
    assert settings.repository_roots == (tmp_path / "data/server/repositories",)
    assert not (tmp_path / "data/local").exists()
    monkeypatch.setenv("IMPACT_SECURE_COOKIES", "0")
    assert Settings.from_env().secure_cookies is False


def test_server_accepts_exact_public_host_and_browser_origin_behind_tls_proxy(tmp_path):
    settings = Settings(
        f"sqlite:///{tmp_path / 'server.db'}", (tmp_path,), mode="server",
        public_url="https://office.internal:8443",
    )
    credential_file = tmp_path / "credentials.txt"
    assert bootstrap(settings, credential_file) == (0, None)
    assert not credential_file.exists()
    app = create_app(settings)
    with app.state.sessions() as db:
        assert db.scalar(select(User)) is None
    for role in ("developer", "reviewer", "admin"):
        create_user(f"work-{role}", "formal-password", role, settings)
    with pytest.raises(ValueError, match="已被使用"):
        create_user("work-developer", "other-password", "admin", settings)
    with pytest.raises(ValueError, match="演示密码"):
        create_user("new-user", DEMO_PASSWORD, "developer", settings)
    assert bootstrap(settings, credential_file) == (0, None)

    login = {"username": "work-developer", "password": "formal-password"}
    headers = {"Host": "office.internal:8443", "X-Requested-With": "ImpactTrace"}
    with TestClient(app, base_url="http://upstream", headers=headers) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/health", headers={"Host": "office.internal"}).status_code == 400
        assert client.get("/api/health", headers={"Host": "elsewhere.invalid", "X-Forwarded-Host": headers["Host"]}).status_code == 400
        assert client.post("/api/auth/login", headers={"Origin": "https://office.internal"}, json=login).status_code == 403
        assert client.post("/api/auth/login", headers={"Origin": "http://office.internal:8443"}, json=login).status_code == 403
        response = client.post("/api/auth/login", headers={"Origin": settings.public_url}, json=login)
        assert response.status_code == 200
        assert response.json()["role"] == "developer"
        assert "secure" in response.headers["set-cookie"].lower()
    with TestClient(app, base_url=settings.public_url, headers={"X-Requested-With": "ImpactTrace"}) as client:
        assert client.post("/api/auth/login", headers={"Origin": settings.public_url}, json=login).status_code == 200
        assert client.get("/api/auth/me").status_code == 200
        assert client.post("/api/auth/logout", headers={"Origin": settings.public_url}).status_code == 204
        assert client.get("/api/auth/me").status_code == 401


def test_server_refuses_demo_passwords_and_old_demo_sessions_from_existing_db(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'previous.db'}"
    local = Settings(database_url, (tmp_path,))
    bootstrap(local, tmp_path / "previous-demo.txt")
    with TestClient(create_app(local), headers={"X-Requested-With": "ImpactTrace"}) as local_client:
        previous_cookies = []
        for name in ("developer", "admin"):
            assert local_client.post("/api/auth/login", json={"username": name, "password": DEMO_PASSWORD}).status_code == 200
            previous_cookies.append(local_client.cookies.pop("impact_session"))
    settings = Settings(database_url, (tmp_path,), mode="server", public_url="http://office.internal:8080")
    assert settings.secure_cookies is False
    with TestClient(create_app(settings), base_url=settings.public_url, headers={"X-Requested-With": "ImpactTrace"}) as client:
        for name in ("developer", "reviewer", "admin"):
            assert client.post("/api/auth/login", json={"username": name, "password": DEMO_PASSWORD}).status_code == 401
        for cookie in previous_cookies:
            client.cookies.set("impact_session", cookie)
            assert client.get("/api/auth/me").status_code == 401
