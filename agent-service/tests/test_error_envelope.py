import asyncio
from uuid import uuid4

import pytest
import structlog
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.exceptions import (
    ApplicationError,
    application_error_handler,
    error_envelope,
    http_exception_handler,
    status_code_to_error_code,
    validation_error_handler,
)
from app.core.request_context import (
    RequestContextMiddleware,
    current_request_id,
)
from app.modules.chat import service
from app.modules.chat.schemas import ChatRequest


class _Payload(BaseModel):
    name: str


class _ConflictError(ApplicationError):
    status_code = 409
    code = "SAMPLE_CONFLICT"
    message = "示例冲突"


class _StreamError(ApplicationError):
    status_code = 502
    code = "UPSTREAM_FAILED"
    message = "上游服务失败"


class _FakeRepository:
    async def find_owned(self, thread_id, user_id):
        return object()


class _FailingAgent:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc

    async def astream_events(self, *args, **kwargs):
        raise self.exc

    async def aget_state(self, config):
        return None

    async def aupdate_state(self, config, update):
        return None


@pytest.fixture
def app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(ApplicationError, application_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)

    @app.get("/ok")
    def ok():
        return {"ok": True}

    @app.get("/context")
    def context():
        return {"request_id": current_request_id()}

    @app.get("/boom")
    def boom():
        raise RuntimeError("internal secret detail")

    @app.get("/conflict")
    def conflict():
        raise _ConflictError()

    @app.get("/http-object")
    def http_object():
        raise HTTPException(status_code=400, detail={"field": "bad"})

    @app.post("/validate")
    def validate(payload: _Payload):
        return {"name": payload.name}

    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def _chat_request() -> ChatRequest:
    return ChatRequest(thread_id=uuid4(), message="你好")


def _preflight(request: ChatRequest):
    return service.ChatPreflight(
        config={"configurable": {"thread_id": str(request.thread_id)}},
        resume=None,
        snapshot=None,
        pending_interrupts={},
    )


def _collect_events(agent, request: ChatRequest):
    service_obj = service.ChatService(object(), agent)
    service_obj.repository = _FakeRepository()

    async def run():
        return [
            event
            async for event in service_obj.stream_chat(
                1, request, _preflight(request)
            )
        ]

    return asyncio.run(run())


def test_success_response_has_request_id(client: TestClient):
    response = client.get("/ok")

    assert response.status_code == 200
    assert response.headers["X-Request-Id"]


def test_valid_request_id_is_echoed(client: TestClient):
    response = client.get("/ok", headers={"X-Request-Id": "req-123.abc"})

    assert response.headers["X-Request-Id"] == "req-123.abc"


def test_invalid_request_id_is_replaced(client: TestClient):
    response = client.get("/ok", headers={"X-Request-Id": "bad/id"})

    generated = response.headers["X-Request-Id"]
    assert generated != "bad/id"
    assert len(generated) == 32


def test_request_id_is_bound_to_context(client: TestClient):
    response = client.get("/context", headers={"X-Request-Id": "ctx-1"})

    assert response.json()["request_id"] == "ctx-1"


def test_unmatched_route_uses_envelope(client: TestClient):
    response = client.get("/missing", headers={"X-Request-Id": "req-404"})

    assert response.status_code == 404
    assert response.json() == {
        "code": "NOT_FOUND",
        "message": "Not Found",
        "request_id": "req-404",
    }


def test_validation_error_has_field_details(client: TestClient):
    response = client.post("/validate", json={})

    body = response.json()
    assert response.status_code == 422
    assert body["code"] == "VALIDATION_ERROR"
    assert body["message"] == "请求参数校验失败"
    assert body["details"][0]["loc"] == ["body", "name"]
    assert {"loc", "msg", "type"} <= body["details"][0].keys()
    assert body["request_id"] == response.headers["X-Request-Id"]


def test_non_string_http_detail_is_placed_in_details(client: TestClient):
    response = client.get("/http-object")

    body = response.json()
    assert response.status_code == 400
    assert body["code"] == "BAD_REQUEST"
    assert body["message"] == "请求参数有误"
    assert body["details"] == {"field": "bad"}
    assert body["request_id"] == response.headers["X-Request-Id"]


def test_application_error_uses_exception_attributes(client: TestClient):
    response = client.get("/conflict", headers={"X-Request-Id": "req-conflict"})

    assert response.status_code == 409
    assert response.json() == {
        "code": "SAMPLE_CONFLICT",
        "message": "示例冲突",
        "request_id": "req-conflict",
    }


def test_unhandled_exception_returns_generic_envelope(client: TestClient):
    response = client.get("/boom", headers={"X-Request-Id": "req-500"})

    assert response.status_code == 500
    assert response.json() == {
        "code": "INTERNAL_ERROR",
        "message": "服务器内部错误",
        "request_id": "req-500",
    }
    assert response.headers["X-Request-Id"] == "req-500"
    assert "RuntimeError" not in response.text
    assert "internal secret detail" not in response.text
    assert "Traceback" not in response.text


def test_debug_app_still_hides_stack():
    app = FastAPI(debug=True)
    app.add_middleware(RequestContextMiddleware)

    @app.get("/boom")
    def boom():
        raise RuntimeError("debug secret detail")

    response = TestClient(app).get("/boom")

    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert "Traceback" not in response.text
    assert "debug secret detail" not in response.text


def test_unhandled_exception_logs_request_id_and_stack(client: TestClient):
    with structlog.testing.capture_logs(
        processors=[structlog.contextvars.merge_contextvars]
    ) as logs:
        client.get("/boom", headers={"X-Request-Id": "req-log"})

    errors = [entry for entry in logs if entry["event"] == "请求处理发生未捕获异常"]
    assert errors
    assert errors[0]["log_level"] == "error"
    assert errors[0]["request_id"] == "req-log"
    assert errors[0]["exc_info"] is True


def test_error_envelope_omits_empty_details():
    envelope = error_envelope("SAMPLE", "消息")

    assert envelope["code"] == "SAMPLE"
    assert envelope["message"] == "消息"
    assert envelope["request_id"] == ""
    assert "details" not in envelope


def test_status_code_mapping_uses_stable_codes():
    assert status_code_to_error_code(404) == "NOT_FOUND"
    assert status_code_to_error_code(418) == "HTTP_418"


def test_stream_unexpected_error_returns_error_event_without_done():
    structlog.contextvars.bind_contextvars(request_id="req-stream")
    try:
        events = _collect_events(
            _FailingAgent(RuntimeError("boom")),
            _chat_request(),
        )
    finally:
        structlog.contextvars.clear_contextvars()

    assert len(events) == 1
    event = events[0]
    assert event.event == "error"
    assert event.data["code"] == "STREAM_ERROR"
    assert event.data["message"] == service.STREAM_ERROR_MESSAGE
    assert event.data["request_id"] == "req-stream"
    assert all(item.event != "done" for item in events)


def test_stream_application_error_uses_exception_code():
    structlog.contextvars.bind_contextvars(request_id="req-app")
    try:
        events = _collect_events(_FailingAgent(_StreamError()), _chat_request())
    finally:
        structlog.contextvars.clear_contextvars()

    assert len(events) == 1
    assert events[0].event == "error"
    assert events[0].data == {
        "code": "UPSTREAM_FAILED",
        "message": "上游服务失败",
        "request_id": "req-app",
    }


def test_stream_cancelled_error_propagates():
    with pytest.raises(asyncio.CancelledError):
        _collect_events(_FailingAgent(asyncio.CancelledError()), _chat_request())
