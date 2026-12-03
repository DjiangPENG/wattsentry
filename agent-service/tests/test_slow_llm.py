from fastapi.testclient import TestClient

from scripts.slow_llm import create_app


def _client() -> TestClient:
    return TestClient(create_app(delay=0))


def test_health():
    response = _client().get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_json_completion_is_openai_compatible():
    response = _client().post(
        "/v1/chat/completions",
        json={
            "model": "slow-llm",
            "messages": [{"role": "user", "content": "你好"}],
            "stream": False,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"]["content"]


def test_stream_completion_returns_sse():
    response = _client().post(
        "/chat/completions",
        json={
            "model": "slow-llm",
            "messages": [{"role": "user", "content": "你好"}],
            "stream": True,
        },
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "data: [DONE]" in response.text


def test_models_endpoint():
    response = _client().get("/v1/models")

    assert response.status_code == 200
    assert response.json()["data"] == []
