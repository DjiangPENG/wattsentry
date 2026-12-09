"""认证与用户隔离冒烟测试。

用法（后端已启动且数据库已迁移）：
    .venv/bin/python scripts/auth_smoke_test.py

注意：注册限流是进程内计数，首次运行前请重启后端；
本脚本会创建 auth_test_* 账号和会话，结束后可按输出清理。
"""

import os
import secrets
import time

import httpx

BASE_URL = os.getenv("WATTSENTRY_BASE_URL", "http://127.0.0.1:8300")
SUFFIX = str(int(time.time()))[-6:]
PASSWORD = secrets.token_urlsafe(16)
WRONG_PASSWORD = f"{PASSWORD}-wrong"

passed = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if not condition:
        raise AssertionError(f"{name} FAILED {detail}")
    passed.append(name)
    print(f"PASS  {name}")


def csrf(client: httpx.Client) -> str:
    value = client.cookies.get("wattsentry_csrf")
    if value:
        return value
    response = client.get("/api/v1/auth/csrf")
    response.raise_for_status()
    return client.cookies.get("wattsentry_csrf") or response.json()["csrf_token"]


def headers(client: httpx.Client, origin: str | None = None) -> dict[str, str]:
    result = {"X-CSRF-Token": csrf(client)}
    if origin:
        result["Origin"] = origin
    return result


def register(client: httpx.Client, username: str, email: str) -> httpx.Response:
    csrf(client)
    return client.post(
        "/api/v1/auth/register",
        headers=headers(client),
        json={
            "username": username,
            "email": email,
            "display_name": username,
            "password": PASSWORD,
        },
    )


def main() -> None:
    suffix = SUFFIX
    user_a = f"auth_test_a_{suffix}"
    user_b = f"auth_test_b_{suffix}"
    email_a = f"{user_a}@example.com"
    email_b = f"{user_b}@example.com"

    # 1. 未获取 CSRF 的写请求必须被拒绝
    with httpx.Client(base_url=BASE_URL, timeout=30) as anonymous:
        response = anonymous.post(
            "/api/v1/auth/register",
            json={
                "username": f"auth_test_x_{suffix}",
                "email": f"auth_test_x_{suffix}@example.com",
                "display_name": "x",
                "password": PASSWORD,
            },
        )
        check("缺少 CSRF 的注册被拒绝", response.status_code == 403, str(response.status_code))

    with httpx.Client(base_url=BASE_URL, timeout=30) as client_a:
        response = register(client_a, user_a, email_a)
        check("注册 A 成功", response.status_code == 201, response.text)
        cookies = " | ".join(response.headers.get_list("set-cookie"))
        check("会话 Cookie 为 HttpOnly", "wattsentry_session=" in cookies and "HttpOnly" in cookies)
        check("会话 Cookie SameSite=Lax", "samesite=lax" in cookies.lower())
        if BASE_URL.startswith("https://"):
            check("会话 Cookie 为 Secure", "Secure" in cookies)
        check("CSRF Cookie 可读且不含会话", "wattsentry_csrf=" in cookies)

        me = client_a.get("/api/v1/auth/me")
        check("注册后 /me 返回当前用户", me.status_code == 200 and me.json()["username"] == user_a)
        user_a_id = me.json()["id"]

        created = client_a.post(
            "/api/v1/chat-threads",
            headers=headers(client_a),
            json={"title": "认证测试会话"},
        )
        check("登录用户可创建会话", created.status_code == 200, created.text)
        thread_id = created.json()["id"]

        renamed = client_a.patch(
            f"/api/v1/chat-threads/{thread_id}",
            headers=headers(client_a),
            json={"title": "认证测试会话-改名"},
        )
        check("本人可重命名会话", renamed.status_code == 200, renamed.text)

        listed = client_a.get("/api/v1/chat-threads")
        check("本人列表包含会话", any(item["id"] == thread_id for item in listed.json()))

    with httpx.Client(base_url=BASE_URL, timeout=30) as client_b:
        response = register(client_b, user_b, email_b)
        check("注册 B 成功", response.status_code == 201, response.text)
        user_b_id = client_b.get("/api/v1/auth/me").json()["id"]

        history = client_b.get(f"/api/v1/chat-threads/{thread_id}/messages")
        check("B 读取 A 的历史返回 404", history.status_code == 404, str(history.status_code))

        rename = client_b.patch(
            f"/api/v1/chat-threads/{thread_id}",
            headers=headers(client_b),
            json={"title": "越权"},
        )
        check("B 重命名 A 的会话返回 404", rename.status_code == 404, str(rename.status_code))

        delete = client_b.delete(
            f"/api/v1/chat-threads/{thread_id}",
            headers=headers(client_b),
        )
        check("B 删除 A 的会话返回 404", delete.status_code == 404, str(delete.status_code))

        chat = client_b.post(
            "/api/v1/chat",
            headers=headers(client_b),
            json={"thread_id": thread_id, "message": "越权对话"},
        )
        check("B 对 A 发起对话返回 404", chat.status_code == 404, str(chat.status_code))

        bad_origin = client_b.post(
            "/api/v1/chat-threads",
            headers=headers(client_b, origin="https://evil.example"),
            json={"title": "坏来源"},
        )
        check("非法 Origin 返回 403", bad_origin.status_code == 403, str(bad_origin.status_code))

    # 重复注册与注册限流
    with httpx.Client(base_url=BASE_URL, timeout=30) as duplicate:
        csrf(duplicate)
        response = duplicate.post(
            "/api/v1/auth/register",
            headers=headers(duplicate),
            json={
                "username": user_a,
                "email": email_a,
                "display_name": "duplicate",
                "password": PASSWORD,
            },
        )
        check("重复用户名返回 409", response.status_code == 409, str(response.status_code))

    with httpx.Client(base_url=BASE_URL, timeout=30) as over_limit:
        csrf(over_limit)
        response = over_limit.post(
            "/api/v1/auth/register",
            headers=headers(over_limit),
            json={
                "username": f"auth_test_over_{suffix}",
                "email": f"auth_test_over_{suffix}@example.com",
                "display_name": "over",
                "password": PASSWORD,
            },
        )
        check("注册超过限流返回 429", response.status_code == 429, str(response.status_code))

    # 登录失败限流
    with httpx.Client(base_url=BASE_URL, timeout=30) as failures:
        csrf(failures)
        missing_user = f"auth_test_missing_{suffix}"
        for _ in range(5):
            response = failures.post(
                "/api/v1/auth/login",
                headers=headers(failures),
                json={"username": missing_user, "password": WRONG_PASSWORD},
            )
            check("登录失败返回 401", response.status_code == 401, str(response.status_code))
        limited = failures.post(
            "/api/v1/auth/login",
            headers=headers(failures),
            json={"username": missing_user, "password": WRONG_PASSWORD},
        )
        check("登录失败超过限流返回 429", limited.status_code == 429, str(limited.status_code))

    # 伪造 x-user-id 不生效
    with httpx.Client(base_url=BASE_URL, timeout=30) as client_a:
        client_a.cookies = httpx.Cookies()
        csrf(client_a)
        login = client_a.post(
            "/api/v1/auth/login",
            headers=headers(client_a),
            json={"username": user_a, "password": PASSWORD},
        )
        check("A 重新登录成功", login.status_code == 200, login.text)
        listed = client_a.get(
            "/api/v1/chat-threads",
            headers={"x-user-id": str(user_b_id)},
        )
        check(
            "伪造 x-user-id 不生效",
            any(item["id"] == thread_id for item in listed.json()),
        )

        wrong = httpx.Client(base_url=BASE_URL, timeout=30)
        csrf(wrong)
        bad_login = wrong.post(
            "/api/v1/auth/login",
            headers=headers(wrong),
            json={"username": user_a, "password": WRONG_PASSWORD},
        )
        check("错误密码返回 401", bad_login.status_code == 401, str(bad_login.status_code))
        wrong.close()

        logout = client_a.post("/api/v1/auth/logout", headers=headers(client_a))
        check("退出返回 204", logout.status_code == 204, str(logout.status_code))
        after = client_a.get("/api/v1/auth/me")
        check("退出后 /me 返回 401", after.status_code == 401, str(after.status_code))

    print(f"\n全部通过：{len(passed)} 项")
    print(f"测试账号：{user_a} / {user_b}")


if __name__ == "__main__":
    main()
