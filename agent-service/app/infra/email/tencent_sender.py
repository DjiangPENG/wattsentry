import asyncio
import json

from app.core.logging import get_logger

from .types import EmailConfigError, EmailMessage, EmailSendError

logger = get_logger(__name__)

_RETRYABLE_CODES = {
    "InternalError",
    "RequestLimitExceeded",
    "ServiceUnavailable",
    "ResourceUnavailable",
}


class TencentSesSender:
    """腾讯云 SES API 模板发送（个人实名账号只能走 API，不能走 SMTP）。"""

    def __init__(self, region: str, secret_id: str, secret_key: str, from_address: str):
        self.region = region
        self.secret_id = secret_id
        self.secret_key = secret_key
        self.from_address = from_address
        self._client = None

    async def send(self, message: EmailMessage) -> None:
        # SDK 是同步阻塞调用，放到线程池避免卡住事件循环
        await asyncio.to_thread(self._send_sync, message)

    def _client_or_raise(self):
        if self._client is not None:
            return self._client
        try:
            from tencentcloud.common import credential
            from tencentcloud.common.profile.client_profile import ClientProfile
            from tencentcloud.common.profile.http_profile import HttpProfile
            from tencentcloud.ses.v20201002 import ses_client
        except ImportError as exc:
            raise EmailConfigError("未安装腾讯云 SES SDK，请先执行 uv sync") from exc

        http_profile = HttpProfile()
        http_profile.endpoint = "ses.tencentcloudapi.com"
        client_profile = ClientProfile(httpProfile=http_profile)
        self._client = ses_client.SesClient(
            credential.Credential(self.secret_id, self.secret_key),
            self.region,
            client_profile,
        )
        return self._client

    def _send_sync(self, message: EmailMessage) -> None:
        from tencentcloud.ses.v20201002 import models

        if not message.template_id.isdigit():
            raise EmailConfigError(f"腾讯云模板 ID 不合法: {message.template_id}")

        request = models.SendEmailRequest()
        request.FromEmailAddress = self.from_address
        request.Destination = [message.to]
        request.Subject = message.subject
        request.Template = models.Template()
        request.Template.TemplateID = int(message.template_id)
        request.Template.TemplateData = json.dumps(message.variables, ensure_ascii=False)

        try:
            self._client_or_raise().SendEmail(request)
        except EmailConfigError:
            raise
        except Exception as exc:
            code = getattr(exc, "code", None) or type(exc).__name__
            retryable = code in _RETRYABLE_CODES or isinstance(
                exc, (TimeoutError, ConnectionError, OSError)
            )
            raise EmailSendError(f"腾讯云 SES 发送失败: {code}", retryable=retryable) from exc
