import asyncio
import secrets
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException as StarletteHTTPException

import app.modules.auth.router as auth_router_module
from app.core.config import settings
from app.infra.email import get_email_service
from app.modules.auth.token_repository import get_email_token_repository, hash_token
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

CSRF_TOKEN = secrets.token_urlsafe(16)
PASSWORD = secrets.token_urlsafe(16)
WRONG_PASSWORD = f"{PASSWORD}-wrong"
NEW_PASSWORD = secrets.token_urlsafe(16)
ANOTHER_PASSWORD = secrets.token_urlsafe(16)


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


class FakeEmailService:
    def __init__(self):
        self.messages = []

    async def send_with_retry(self, message):
        self.messages.append(message)


class FakeEmailTokenRepository:
    def __init__(self, store):
        self.store = store
        self.counter = 0

    async def issue(self, user_id, purpose, ttl_minutes):
        now = datetime.now(timezone.utc)
        for record in self.store["tokens"].values():
            if (
                record["user_id"] == user_id
                and record["purpose"] == purpose
                and record["used_at"] is None
            ):
                record["used_at"] = now
        self.counter += 1
        raw_token = f"test-token-{purpose}-{self.counter}-abcdefghij"
        self.store["tokens"][raw_token] = {
            "user_id": user_id,
            "purpose": purpose,
            "expires_at": now + timedelta(minutes=ttl_minutes),
            "used_at": None,
        }
        return raw_token

    async def consume(self, purpose, raw_token):
        now = datetime.now(timezone.utc)
        record = self.store["tokens"].get(raw_token)
        if (
            record is None
            or record["purpose"] != purpose
            or record["used_at"] is not None
            or record["expires_at"] <= now
        ):
            return None
        record["used_at"] = now
        return record["user_id"]


@pytest.fixture
def auth_client(monkeypatch):
    store = {
        "by_username": {},
        "by_email": {},
        "by_id": {},
        "added": [],
        "tokens": {},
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
    token_repository = FakeEmailTokenRepository(store)
    email_service = FakeEmailService()
    store["emails"] = email_service.messages

    app.include_router(auth_router)
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_email_token_repository] = lambda: token_repository
    app.dependency_overrides[get_email_service] = lambda: email_service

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
        password_hash=hash_password(PASSWORD),
        last_login_at=None,
        email_verified_at=None,
        token_version=0,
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
            "password": PASSWORD,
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
        json={"username": "alice", "password": WRONG_PASSWORD},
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
        json={"username": "alice", "password": PASSWORD},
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
        json={"username": "alice", "password": PASSWORD},
        headers={**_csrf_headers(client), "Origin": "https://testserver:8443"},
    )

    assert response.status_code == 200


def test_whitelisted_origin_passes_origin_check(auth_client, monkeypatch):
    monkeypatch.setattr(settings.auth, "allowed_origins", "https://allowed.example")
    client, store = auth_client
    _seed_user(store)

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": PASSWORD},
        headers={**_csrf_headers(client), "Origin": "https://allowed.example"},
    )

    assert response.status_code == 200


def test_cross_origin_post_is_rejected(auth_client, monkeypatch):
    monkeypatch.setattr(settings.auth, "allowed_origins", "https://allowed.example")
    client, store = auth_client
    _seed_user(store)

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": PASSWORD},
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
            "password": PASSWORD,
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
        json={"username": "ALICE", "password": PASSWORD},
        headers=_csrf_headers(client),
    )

    assert response.status_code == 200
    assert response.json()["username"] == "Alice"


def _last_email(store, purpose):
    matches = [message for message in store["emails"] if message.purpose == purpose]
    assert matches, f"没有找到 {purpose} 邮件"
    return matches[-1]


def _set_cookie(client, name, value):
    for cookie in list(client.cookies.jar):
        if cookie.name == name:
            client.cookies.jar.clear(cookie.domain, cookie.path, cookie.name)
    client.cookies.set(name, value)


def test_register_sends_verification_and_confirm_marks_verified(auth_client):
    client, store = auth_client

    response = _register(client, "樱信", "yingxin@example.com")
    assert response.status_code == 201

    message = _last_email(store, "verify_email")
    token = message.variables["token"]
    assert message.subject == "验证你的 WattSentry 邮箱"
    assert f"/verify-email#token={token}" in message.link

    confirm = client.post(
        "/api/v1/auth/email/verification/confirm",
        json={"token": token},
        headers=_csrf_headers(client),
    )
    assert confirm.status_code == 204
    assert client.get("/api/v1/auth/me").json()["emailVerified"] is True


def test_verification_confirm_rejects_expired_and_reused_token(auth_client):
    client, store = auth_client
    assert _register(client, "alice", "alice@example.com").status_code == 201
    token = _last_email(store, "verify_email").variables["token"]

    first = client.post(
        "/api/v1/auth/email/verification/confirm",
        json={"token": token},
        headers=_csrf_headers(client),
    )
    assert first.status_code == 204
    second = client.post(
        "/api/v1/auth/email/verification/confirm",
        json={"token": token},
        headers=_csrf_headers(client),
    )
    assert second.status_code == 400

    assert _register(client, "bob", "bob@example.com").status_code == 201
    expired = _last_email(store, "verify_email").variables["token"]
    store["tokens"][expired]["expires_at"] = datetime.now(timezone.utc) - timedelta(minutes=1)
    expired_response = client.post(
        "/api/v1/auth/email/verification/confirm",
        json={"token": expired},
        headers=_csrf_headers(client),
    )
    assert expired_response.status_code == 400


def test_verified_user_requesting_verification_is_noop(auth_client):
    client, store = auth_client
    user = _seed_user(store)
    user.email_verified_at = datetime.now(timezone.utc)
    _set_cookie(client, SESSION_COOKIE, create_access_token(user.id, 0))
    before = len(store["emails"])

    response = client.post(
        "/api/v1/auth/email/verification/send",
        headers=_csrf_headers(client),
    )

    assert response.status_code == 204
    assert len(store["emails"]) == before


def test_verification_resend_is_rate_limited(auth_client, monkeypatch):
    client, store = auth_client
    user = _seed_user(store)
    _set_cookie(client, SESSION_COOKIE, create_access_token(user.id, 0))
    monkeypatch.setattr(auth_router_module, "is_limited", rate_limit_module.is_limited)
    monkeypatch.setattr(auth_router_module, "record_hit", rate_limit_module.record_hit)
    monkeypatch.setattr(auth_router_module, "reset_hits", rate_limit_module.reset_hits)

    key = f"verify_email:{user.id}"
    rate_limit_module.reset_hits(key)
    try:
        first = client.post(
            "/api/v1/auth/email/verification/send",
            headers=_csrf_headers(client),
        )
        second = client.post(
            "/api/v1/auth/email/verification/send",
            headers=_csrf_headers(client),
        )
        assert first.status_code == 204
        assert second.status_code == 429
        assert second.headers["Retry-After"] == str(
            settings.auth.email_verification_interval_seconds
        )
        assert "分钟后再试" in second.json()["message"]
    finally:
        rate_limit_module.reset_hits(key)


def test_password_reset_request_is_uniform_and_only_sends_for_active_users(auth_client):
    client, store = auth_client
    user = _seed_user(store)

    missing = client.post(
        "/api/v1/auth/password/reset/request",
        json={"email": "nobody@example.com"},
        headers=_csrf_headers(client),
    )
    assert missing.status_code == 204
    assert store["emails"] == []

    user.status = "disabled"
    disabled = client.post(
        "/api/v1/auth/password/reset/request",
        json={"email": "alice@example.com"},
        headers=_csrf_headers(client),
    )
    assert disabled.status_code == 204
    assert store["emails"] == []

    user.status = "active"
    sent = client.post(
        "/api/v1/auth/password/reset/request",
        json={"email": "alice@example.com"},
        headers=_csrf_headers(client),
    )
    assert sent.status_code == 204
    message = _last_email(store, "reset_password")
    assert message.subject == "重置你的 WattSentry 密码"
    assert "/reset-password#token=" in message.link


def test_password_reset_request_is_rate_limited(auth_client, monkeypatch):
    client, store = auth_client
    _seed_user(store)
    monkeypatch.setattr(auth_router_module, "is_limited", rate_limit_module.is_limited)
    monkeypatch.setattr(auth_router_module, "record_hit", rate_limit_module.record_hit)
    monkeypatch.setattr(auth_router_module, "reset_hits", rate_limit_module.reset_hits)

    email_key = f"reset_email:{hash_token('alice@example.com')}"
    ip_key = "reset_ip:testclient"
    rate_limit_module.reset_hits(email_key)
    rate_limit_module.reset_hits(ip_key)
    try:
        for _ in range(settings.auth.password_reset_email_limit):
            response = client.post(
                "/api/v1/auth/password/reset/request",
                json={"email": "alice@example.com"},
                headers=_csrf_headers(client),
            )
            assert response.status_code == 204

        blocked = client.post(
            "/api/v1/auth/password/reset/request",
            json={"email": "alice@example.com"},
            headers=_csrf_headers(client),
        )
        assert blocked.status_code == 429
    finally:
        rate_limit_module.reset_hits(email_key)
        rate_limit_module.reset_hits(ip_key)


def test_password_reset_updates_password_and_invalidates_old_sessions(auth_client):
    client, store = auth_client
    user = _seed_user(store)

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": PASSWORD},
        headers=_csrf_headers(client),
    )
    assert login.status_code == 200
    old_session = next(
        cookie.value for cookie in client.cookies.jar if cookie.name == SESSION_COOKIE
    )

    request = client.post(
        "/api/v1/auth/password/reset/request",
        json={"email": "alice@example.com"},
        headers=_csrf_headers(client),
    )
    assert request.status_code == 204
    token = _last_email(store, "reset_password").variables["token"]

    confirm = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": token, "new_password": NEW_PASSWORD},
        headers=_csrf_headers(client),
    )
    assert confirm.status_code == 204

    _set_cookie(client, SESSION_COOKIE, old_session)
    assert client.get("/api/v1/auth/me").status_code == 401

    old_login = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": PASSWORD},
        headers=_csrf_headers(client),
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": NEW_PASSWORD},
        headers=_csrf_headers(client),
    )
    assert new_login.status_code == 200


def test_password_reset_confirm_rejects_reused_token(auth_client):
    client, store = auth_client
    _seed_user(store)

    client.post(
        "/api/v1/auth/password/reset/request",
        json={"email": "alice@example.com"},
        headers=_csrf_headers(client),
    )
    token = _last_email(store, "reset_password").variables["token"]

    first = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": token, "new_password": NEW_PASSWORD},
        headers=_csrf_headers(client),
    )
    second = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": token, "new_password": ANOTHER_PASSWORD},
        headers=_csrf_headers(client),
    )

    assert first.status_code == 204
    assert second.status_code == 400


def test_password_reset_confirm_rejects_expired_token(auth_client):
    client, store = auth_client
    _seed_user(store)

    client.post(
        "/api/v1/auth/password/reset/request",
        json={"email": "alice@example.com"},
        headers=_csrf_headers(client),
    )
    token = _last_email(store, "reset_password").variables["token"]
    store["tokens"][token]["expires_at"] = datetime.now(timezone.utc) - timedelta(minutes=1)

    response = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": token, "new_password": NEW_PASSWORD},
        headers=_csrf_headers(client),
    )

    assert response.status_code == 400


def test_old_token_without_tv_is_valid_until_version_changes(auth_client):
    client, store = auth_client
    user = _seed_user(store)
    now = datetime.now(timezone.utc)
    legacy_token = jwt.encode(
        {
            "sub": str(user.id),
            "iat": now,
            "exp": now + timedelta(minutes=10),
        },
        settings.auth.jwt_secret,
        algorithm=settings.auth.jwt_algorithm,
    )
    _set_cookie(client, SESSION_COOKIE, legacy_token)

    assert client.get("/api/v1/auth/me").status_code == 200
    user.token_version = 1
    assert client.get("/api/v1/auth/me").status_code == 401


def test_profile_email_change_clears_verification():
    from app.modules.profile.repository import ProfileRepository

    user = SimpleNamespace(
        email="old@example.com",
        display_name="Alice",
        email_verified_at=datetime.now(timezone.utc),
    )
    repository = ProfileRepository(None)
    asyncio.run(repository.update_profile(user, None, "new@example.com"))

    assert user.email == "new@example.com"
    assert user.email_verified_at is None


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
                json={"username": variants[index % len(variants)], "password": WRONG_PASSWORD},
                headers=_csrf_headers(client),
            )
            assert response.status_code == 401

        blocked = client.post(
            "/api/v1/auth/login",
            json={"username": "Alice", "password": WRONG_PASSWORD},
            headers=_csrf_headers(client),
        )
        assert blocked.status_code == 429
    finally:
        rate_limit_module.reset_hits(key)
