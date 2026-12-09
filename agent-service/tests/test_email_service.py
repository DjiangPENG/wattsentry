import asyncio
import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest

import app.infra.email.log_sender as log_sender_module
import app.infra.email.service as email_service_module
from app.core.config import settings
from app.infra.email import EmailConfigError, EmailMessage, EmailService, EmailSendError
from app.infra.email.log_sender import LogEmailSender
from app.infra.email.service import build_email_service
from app.infra.email.tencent_sender import TencentSesSender


class FakeLogger:
    def __init__(self):
        self.calls = []

    def info(self, event, **kwargs):
        self.calls.append(("info", event, kwargs))

    def warning(self, event, **kwargs):
        self.calls.append(("warning", event, kwargs))

    def error(self, event, **kwargs):
        self.calls.append(("error", event, kwargs))


def _message(purpose="verify_email", token=None):
    token = token or uuid4().hex
    return EmailMessage(
        to="user@example.com",
        subject="验证你的 WattSentry 邮箱",
        template_id="123456",
        variables={"token": token},
        link=f"https://example.com/verify-email#token={token}",
        purpose=purpose,
    )


def test_email_defaults_to_log_provider():
    assert settings.email.provider == "log"
    assert settings.email.verify_ttl_minutes == 1440
    assert settings.email.reset_ttl_minutes == 30


def test_tencent_provider_requires_config(monkeypatch):
    monkeypatch.setattr(settings.email, "provider", "tencent_ses")

    with pytest.raises(EmailConfigError) as exc_info:
        build_email_service()

    assert "TENCENT_SES_SECRET_ID" in str(exc_info.value)


def test_unknown_provider_is_rejected(monkeypatch):
    monkeypatch.setattr(settings.email, "provider", "unknown")

    with pytest.raises(EmailConfigError):
        build_email_service()


def test_log_sender_writes_outbox_without_leaking_token_to_logger(tmp_path, monkeypatch):
    fake_logger = FakeLogger()
    monkeypatch.setattr(log_sender_module, "logger", fake_logger)
    sender = LogEmailSender(tmp_path)
    message = _message()

    asyncio.run(sender.send(message))

    files = list(tmp_path.glob("*.json"))
    assert len(files) == 1
    payload = json.loads(files[0].read_text(encoding="utf-8"))
    assert payload["variables"]["token"] == message.variables["token"]
    assert files[0].stat().st_mode & 0o777 == 0o600

    logged = repr(fake_logger.calls)
    assert message.variables["token"] not in logged


class _FlakySender:
    def __init__(self, failures):
        self.failures = failures
        self.attempts = 0

    async def send(self, message):
        self.attempts += 1
        if self.attempts <= self.failures:
            raise EmailSendError("temporary", retryable=True)


def test_email_service_retries_until_success(monkeypatch):
    fake_logger = FakeLogger()
    monkeypatch.setattr(email_service_module, "logger", fake_logger)

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(email_service_module.asyncio, "sleep", no_sleep)
    sender = _FlakySender(failures=2)
    message = _message()

    asyncio.run(EmailService(sender).send_with_retry(message))

    assert sender.attempts == 3
    events = [event for _, event, _ in fake_logger.calls]
    assert "email_sent" in events
    assert message.variables["token"] not in repr(fake_logger.calls)


def test_email_service_does_not_retry_permanent_failure(monkeypatch):
    fake_logger = FakeLogger()
    monkeypatch.setattr(email_service_module, "logger", fake_logger)

    class _PermanentSender:
        attempts = 0

        async def send(self, message):
            self.attempts += 1
            raise EmailSendError("invalid template", retryable=False)

    sender = _PermanentSender()
    asyncio.run(EmailService(sender).send_with_retry(_message()))

    assert sender.attempts == 1
    events = [event for _, event, _ in fake_logger.calls]
    assert "email_send_failed" in events


class _FakeTencentClient:
    def __init__(self, error=None):
        self.requests = []
        self.error = error

    def SendEmail(self, request):
        self.requests.append(request)
        if self.error is not None:
            raise self.error


class _FakeSdkError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def test_tencent_sender_builds_template_request(monkeypatch):
    client = _FakeTencentClient()
    sender = TencentSesSender(
        "ap-guangzhou", uuid4().hex, uuid4().hex, "no-reply@mail.example.com"
    )
    monkeypatch.setattr(sender, "_client_or_raise", lambda: client)
    message = _message()

    sender._send_sync(message)

    request = client.requests[0]
    assert request.FromEmailAddress == "no-reply@mail.example.com"
    assert request.Destination == ["user@example.com"]
    assert request.Subject == "验证你的 WattSentry 邮箱"
    assert request.Template.TemplateID == 123456
    assert json.loads(request.Template.TemplateData) == message.variables


def test_tencent_sender_maps_retryable_and_permanent_errors(monkeypatch):
    retryable_sender = TencentSesSender("ap-guangzhou", uuid4().hex, uuid4().hex, "a@b.com")
    monkeypatch.setattr(
        retryable_sender, "_client_or_raise", lambda: _FakeTencentClient(_FakeSdkError("InternalError"))
    )
    with pytest.raises(EmailSendError) as retryable:
        retryable_sender._send_sync(_message())
    assert retryable.value.retryable is True

    permanent_sender = TencentSesSender("ap-guangzhou", uuid4().hex, uuid4().hex, "a@b.com")
    monkeypatch.setattr(
        permanent_sender,
        "_client_or_raise",
        lambda: _FakeTencentClient(_FakeSdkError("InvalidTemplateID")),
    )
    with pytest.raises(EmailSendError) as permanent:
        permanent_sender._send_sync(_message())
    assert permanent.value.retryable is False


def test_tencent_sdk_is_importable_without_network():
    from tencentcloud.ses.v20201002 import ses_client  # noqa: F401
