from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException as StarletteHTTPException

import app.modules.auth.router as auth_router_module
from app.core.config import settings
from app.core.exceptions import (
    ApplicationError,
    application_error_handler,
    http_exception_handler,
    validation_error_handler,
)
from app.core.request_context import RequestContextMiddleware
from app.infra.database import get_session
from app.modules.auth import dependencies as auth_dependencies
from app.modules.auth import rate_limit as rate_limit_module
from app.modules.auth.router import router as auth_router
from app.modules.auth.security import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    create_access_token,
    hash_password,
)

CSRF_TOKEN = "test-csrf-token"


class _AsyncNullContext:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False


class FakeSession:
    def __init__(self, store):
        self.store = store

    def begin(self):
        return _AsyncNullContext()

    def add(self, obj):
        self.store["added"].append(obj)


class FakeSessionFactory:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *exc_info):
        return False


@pytest.fixture
def auth_client(monkeypatch):
    store = {
        "by_username": {},
        "by_email": {},
        "by_id": {},
        "added": [],
    }

    class FakeUserRepository:
        def __init__(self, session):
            self.session = session

        async def get_by_username(self, username):
            wanted = username.lower()
            for key, user in store["by_username"].items():
                if key.lower() == wanted:
                    return user
            return None

        async def get_by_email(self, email):
            return store["by_email"].get(email)

        async def get_by_id(self, user_id):
            return store["by_id"].get(user_id)

        async def add(self, user):
            user.id = len(store["added"]) + 1
            store["added"].append(user)
            store["by_username"][user.username] = user
            store["by_email"][user.email] = user
            store["by_id"][user.id] = user

    monkeypatch.setattr(auth_router_module, "UserRepository", FakeUserRepository)
    monkeypatch.setattr(auth_dependencies, "UserRepository", FakeUserRepository)
    monkeypatch.setattr(auth_router_module, "is_limited", lambda *args, **kwargs: False)
    monkeypatch.setattr(auth_router_module, "record_hit", lambda *args, **kwargs: None)
    monkeypatch.setattr(auth_router_module, "reset_hits", lambda *args, **kwargs: None)

    session = FakeSession(store)
    monkeypatch.setattr(
        auth_dependencies,
        "AsyncSessionFactory",
        lambda: FakeSessionFactory(session),
    )

    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(ApplicationError, application_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.include_router(auth_router)
    app.dependency_overrides[get_session] = lambda: session

    client = TestClient(app, base_url="https://testserver")
    return client, store


def _csrf_headers(client):
    # 服务端成功响应会换发新的 CSRF Cookie；先清掉旧值，保证 Cookie 与请求头一致
    for cookie in list(client.cookies.jar):
        if cookie.name == CSRF_COOKIE:
            client.cookies.jar.clear(cookie.domain, cookie.path, cookie.name)
    client.cookies.set(CSRF_COOKIE, CSRF_TOKEN)
    return {"X-CSRF-Token": CSRF_TOKEN}


def _seed_user(store, username="alice"):
    user = SimpleNamespace(
        id=1,
        username=username,
        email="alice@example.com",
        display_name="Alice",
        status="active",
        password_hash=hash_password("correct-password"),
        last_login_at=None,
    )
    store["by_username"][user.username] = user
    store["by_email"][user.email] = user
    store["by_id"][user.id] = user
    return user


def test_register_success_sets_cookies(auth_client):
    client, store = auth_client

    response = client.post(
        "/api/v1/auth/register",
        json={
            "username": "alice",
            "email": "alice@example.com",
            "display_name": "Alice",
            "password": "correct-password",
        },
        headers=_csrf_headers(client),
    )

    assert response.status_code == 201
    assert response.json()["username"] == "alice"
    assert response.cookies.get(SESSION_COOKIE)
    assert response.cookies.get(CSRF_COOKIE)
    assert store["added"][0].username == "alice"


def test_login_wrong_password_returns_envelope(auth_client):
    client, store = auth_client
    _seed_user(store)

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "wrong-password"},
        headers=_csrf_headers(client),
    )

    body = response.json()
    assert response.status_code == 401
    assert body["code"] == "UNAUTHORIZED"
    assert body["message"] == "用户名或密码错误"
    assert body["request_id"] == response.headers["X-Request-Id"]


def test_me_without_session_returns_envelope(auth_client):
    client, _ = auth_client

    response = client.get("/api/v1/auth/me")

    body = response.json()
    assert response.status_code == 401
    assert body["code"] == "UNAUTHORIZED"
    assert body["message"] == "登录已失效，请重新登录"
    assert body["request_id"] == response.headers["X-Request-Id"]


def test_me_with_session_returns_user(auth_client):
    client, store = auth_client
    user = _seed_user(store)

    client.cookies.set(SESSION_COOKIE, create_access_token(user.id))
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 200
    assert response.json()["username"] == "alice"


def test_post_without_csrf_returns_envelope(auth_client):
    client, store = auth_client
    _seed_user(store)

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "correct-password"},
    )

    body = response.json()
    assert response.status_code == 403
    assert body["code"] == "FORBIDDEN"
    assert "CSRF" in body["message"]
    assert body["request_id"] == response.headers["X-Request-Id"]


def test_same_host_origin_passes_origin_check(auth_client, monkeypatch):
    monkeypatch.setattr(settings.auth, "allowed_origins", "https://allowed.example")
    client, store = auth_client
    _seed_user(store)

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "correct-password"},
        headers={**_csrf_headers(client), "Origin": "https://testserver:8443"},
    )

    assert response.status_code == 200


def test_whitelisted_origin_passes_origin_check(auth_client, monkeypatch):
    monkeypatch.setattr(settings.auth, "allowed_origins", "https://allowed.example")
    client, store = auth_client
    _seed_user(store)

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "correct-password"},
        headers={**_csrf_headers(client), "Origin": "https://allowed.example"},
    )

    assert response.status_code == 200


def test_cross_origin_post_is_rejected(auth_client, monkeypatch):
    monkeypatch.setattr(settings.auth, "allowed_origins", "https://allowed.example")
    client, store = auth_client
    _seed_user(store)

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "correct-password"},
        headers={**_csrf_headers(client), "Origin": "https://evil.example"},
    )

    body = response.json()
    assert response.status_code == 403
    assert body["code"] == "FORBIDDEN"
    assert body["message"] == "非法请求来源"


def _register(client, username, email="new@example.com"):
    return client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "display_name": "New User",
            "password": "correct-password",
        },
        headers=_csrf_headers(client),
    )


def test_register_accepts_two_char_chinese_username(auth_client):
    client, store = auth_client

    response = _register(client, "樱信", "yingxin@example.com")

    assert response.status_code == 201
    assert response.json()["username"] == "樱信"
    assert store["added"][0].username == "樱信"


@pytest.mark.parametrize(
    "username",
    ["a", "a" * 33, "abc def", "abc😀", "@abc", "ab.cd"],
)
def test_register_rejects_invalid_usernames(auth_client, username):
    client, store = auth_client

    response = _register(client, username)

    assert response.status_code == 422
    assert store["added"] == []


def test_register_normalizes_fullwidth_username(auth_client):
    client, store = auth_client

    response = _register(client, "ＡＢＣ", "fullwidth@example.com")

    assert response.status_code == 201
    assert store["added"][0].username == "ABC"


def test_register_trims_username(auth_client):
    client, store = auth_client

    response = _register(client, "  alice  ", "trim@example.com")

    assert response.status_code == 201
    assert store["added"][0].username == "alice"


def test_register_duplicate_username_is_case_insensitive(auth_client):
    client, store = auth_client

    assert _register(client, "Alice", "alice@example.com").status_code == 201
    response = _register(client, "ALICE", "another@example.com")

    assert response.status_code == 409, response.json()
    assert len(store["added"]) == 1


def test_login_username_is_case_insensitive(auth_client):
    client, store = auth_client
    _seed_user(store, username="Alice")

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "ALICE", "password": "correct-password"},
        headers=_csrf_headers(client),
    )

    assert response.status_code == 200
    assert response.json()["username"] == "Alice"


def test_login_failure_limit_merges_case_variants(auth_client, monkeypatch):
    client, store = auth_client
    _seed_user(store)
    monkeypatch.setattr(auth_router_module, "is_limited", rate_limit_module.is_limited)
    monkeypatch.setattr(auth_router_module, "record_hit", rate_limit_module.record_hit)
    monkeypatch.setattr(auth_router_module, "reset_hits", rate_limit_module.reset_hits)

    key = "login:testclient:alice"
    rate_limit_module.reset_hits(key)
    try:
        variants = ["Alice", "alice", "ALICE", "aLiCe"]
        for index in range(settings.auth.login_failure_limit):
            response = client.post(
                "/api/v1/auth/login",
                json={"username": variants[index % len(variants)], "password": "wrong-password"},
                headers=_csrf_headers(client),
            )
            assert response.status_code == 401

        blocked = client.post(
            "/api/v1/auth/login",
            json={"username": "Alice", "password": "wrong-password"},
            headers=_csrf_headers(client),
        )
        assert blocked.status_code == 429
    finally:
        rate_limit_module.reset_hits(key)
