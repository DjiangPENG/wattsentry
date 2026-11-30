import pytest

from app.agents.intent_router import (
    match_social_intent,
    normalize_message,
    response_by_social_intent,
)


def test_normalize_message_strips_punctuation_and_lowercases():
    assert normalize_message(" 你好！ ") == "你好"
    assert normalize_message("Hello, World!") == "helloworld"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("你好", "greeting"),
        ("您好呀", "greeting"),
        ("嗨", "greeting"),
        ("哈喽", "greeting"),
        ("hello", "greeting"),
        ("HI", "greeting"),
        ("在吗", "greeting"),
        ("你好！", "greeting"),
        ("谢谢", "thanks"),
        ("谢谢您", "thanks"),
        ("多谢你", "thanks"),
        ("感谢", "thanks"),
        ("辛苦了", "thanks"),
        ("谢谢。", "thanks"),
        ("再见", "goodbye"),
        ("拜拜", "goodbye"),
        ("先这样", "goodbye"),
        ("没事了", "goodbye"),
        ("谢谢你帮我查工单", None),
        ("查一下ticket", None),
        ("好的", None),
        ("", None),
    ],
)
def test_match_social_intent(message, expected):
    assert match_social_intent(message) == expected


@pytest.mark.parametrize(
    ("intent", "expected"),
    [
        ("greeting", "您好，我是您的网优助手，可以帮您咨询文档、推荐方案或办理运维工单。"),
        ("thanks", "不客气，后续有运维问题可以随时问我。"),
        ("goodbye", "好的，后续需要帮助时随时联系我。"),
    ],
)
def test_response_by_social_intent(intent, expected):
    assert response_by_social_intent(intent) == expected


def test_response_by_social_intent_unknown_returns_none():
    assert response_by_social_intent("unknown") is None
