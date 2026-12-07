from dataclasses import dataclass


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    template_id: str
    variables: dict[str, str]
    link: str
    purpose: str


class EmailConfigError(RuntimeError):
    """邮件提供方配置缺失或不支持。"""


class EmailSendError(Exception):
    def __init__(self, message: str, *, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable
