import asyncio
from functools import lru_cache

from app.core.config import APP_ROOT, settings
from app.core.logging import get_logger

from .log_sender import LogEmailSender
from .tencent_sender import TencentSesSender
from .types import EmailConfigError, EmailMessage, EmailSendError

logger = get_logger(__name__)

_MAX_ATTEMPTS = 3


class EmailService:
    def __init__(self, sender):
        self.sender = sender

    async def send_with_retry(self, message: EmailMessage) -> None:
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            try:
                await self.sender.send(message)
                # 只记录元信息，不记录模板变量中的令牌
                logger.info(
                    "email_sent",
                    to=message.to,
                    subject=message.subject,
                    template=message.template_id,
                    purpose=message.purpose,
                    attempts=attempt,
                )
                return
            except EmailConfigError as exc:
                logger.error(
                    "email_config_error",
                    to=message.to,
                    purpose=message.purpose,
                    error=str(exc),
                )
                return
            except EmailSendError as exc:
                if not exc.retryable or attempt == _MAX_ATTEMPTS:
                    logger.error(
                        "email_send_failed",
                        to=message.to,
                        subject=message.subject,
                        purpose=message.purpose,
                        attempts=attempt,
                        error=str(exc),
                    )
                    return
                logger.warning(
                    "email_send_retry",
                    to=message.to,
                    purpose=message.purpose,
                    attempt=attempt,
                    error=str(exc),
                )
                await asyncio.sleep(2 ** (attempt - 1))
            except Exception as exc:
                logger.error(
                    "email_send_failed",
                    to=message.to,
                    purpose=message.purpose,
                    attempts=attempt,
                    error=type(exc).__name__,
                )
                return


def build_email_service() -> EmailService:
    provider = settings.email.provider.strip().lower()
    if provider == "log":
        return EmailService(LogEmailSender(APP_ROOT / "logs" / "email-outbox"))
    if provider == "tencent_ses":
        missing = settings.email.missing_tencent_fields()
        if missing:
            raise EmailConfigError("缺少邮件配置项: " + ", ".join(missing))
        return EmailService(
            TencentSesSender(
                region=settings.email.tencent_region,
                secret_id=settings.email.tencent_secret_id,
                secret_key=settings.email.tencent_secret_key,
                from_address=settings.email.tencent_from_address,
            )
        )
    raise EmailConfigError(f"不支持的 EMAIL_PROVIDER: {settings.email.provider}")


@lru_cache
def get_email_service() -> EmailService:
    return build_email_service()


def reset_email_service() -> None:
    get_email_service.cache_clear()
