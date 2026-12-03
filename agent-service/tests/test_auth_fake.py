from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException as StarletteHTTPException

import app.modules.auth.router as auth_router_module
from app.core.exceptions import (
    ApplicationError,
    application_error_handler,
    http_exception_handler,
    validation_error_handler,
)
from app.core.request_context import RequestContextMiddleware
from app.infra.database import get_session
from app.modules.auth import dependencies as auth_dependencies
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
            return store["by_username"].get(username)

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
    client.cookies.set(CSRF_COOKIE, CSRF_TOKEN)
    return {"X-CSRF-Token": CSRF_TOKEN}


def _seed_user(store):
    user = SimpleNamespace(
        id=1,
        username="alice",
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
