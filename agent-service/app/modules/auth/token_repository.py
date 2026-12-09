import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session

from .models import AuthEmailToken

PURPOSE_VERIFY_EMAIL = "verify_email"
PURPOSE_RESET_PASSWORD = "reset_password"  # pragma: allowlist secret


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class EmailTokenRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def issue(self, user_id: int, purpose: str, ttl_minutes: int) -> str:
        raw_token = new_token()
        now = datetime.now(timezone.utc)
        # 同一用户同一用途只保留最新令牌
        await self.session.execute(
            update(AuthEmailToken)
            .where(
                AuthEmailToken.user_id == user_id,
                AuthEmailToken.purpose == purpose,
                AuthEmailToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        self.session.add(
            AuthEmailToken(
                user_id=user_id,
                purpose=purpose,
                token_hash=hash_token(raw_token),
                expires_at=now + timedelta(minutes=ttl_minutes),
            )
        )
        await self.session.flush()
        return raw_token

    async def consume(self, purpose: str, raw_token: str) -> int | None:
        """原子消费令牌，返回 user_id；过期、已用或不存在时返回 None。"""
        now = datetime.now(timezone.utc)
        result = await self.session.scalar(
            update(AuthEmailToken)
            .where(
                AuthEmailToken.token_hash == hash_token(raw_token),
                AuthEmailToken.purpose == purpose,
                AuthEmailToken.used_at.is_(None),
                AuthEmailToken.expires_at > now,
            )
            .values(used_at=now)
            .returning(AuthEmailToken.user_id)
        )
        return int(result) if result is not None else None


def get_email_token_repository(
    session: AsyncSession = Depends(get_session),
) -> EmailTokenRepository:
    return EmailTokenRepository(session)
