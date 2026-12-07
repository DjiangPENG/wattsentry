import json
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.core.logging import get_logger

from .types import EmailMessage

logger = get_logger(__name__)


class LogEmailSender:
    """开发/测试用：把邮件写入本地 outbox，不调用外部服务。"""

    def __init__(self, outbox_dir: Path):
        self.outbox_dir = outbox_dir

    async def send(self, message: EmailMessage) -> None:
        self.outbox_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        path = self.outbox_dir / f"{stamp}-{uuid4().hex[:8]}-{message.purpose}.json"
        payload = {
            "to": message.to,
            "subject": message.subject,
            "template_id": message.template_id,
            "variables": message.variables,
            "link": message.link,
            "purpose": message.purpose,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(path, 0o600)
        # 只记录元信息；令牌只存在于受权限保护的本地 outbox 文件中
        logger.info(
            "email_logged",
            to=message.to,
            subject=message.subject,
            template=message.template_id,
            purpose=message.purpose,
            outbox=str(path),
        )
