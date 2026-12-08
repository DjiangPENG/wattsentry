import asyncio

from app.agents.intent_router import IntentRouter
from app.agents.schemas import RouteResult


class _FakeModel:
    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.calls = []

    async def ainvoke(self, messages):
        self.calls.append(messages)
        if self.exc is not None:
            raise self.exc
        return self.result


def _router(model: _FakeModel) -> IntentRouter:
    router = object.__new__(IntentRouter)
    router.route_model = model
    return router


def test_aroute_returns_structured_result_from_async_model():
    expected = RouteResult(intent="ticket", reason="查询工单")
    model = _FakeModel(result=expected)

    result = asyncio.run(_router(model).aroute("帮我查工单", "上轮对话"))

    assert result is expected
    assert len(model.calls) == 1


def test_aroute_social_message_skips_model():
    model = _FakeModel()

    result = asyncio.run(_router(model).aroute("你好", ""))

    assert "网优助手" in result
    assert model.calls == []


def test_aroute_falls_back_when_model_fails():
    model = _FakeModel(exc=RuntimeError("model down"))

    result = asyncio.run(_router(model).aroute("帮我查工单", ""))

    assert isinstance(result, RouteResult)
    assert result.intent == "fallback"
    assert result.reason == "模型意图识别失败"
