import asyncio
from datetime import datetime, timezone

from app.modules.auth.token_repository import (
    PURPOSE_VERIFY_EMAIL,
    EmailTokenRepository,
    hash_token,
)


class _CaptureSession:
    def __init__(self):
        self.executed = []
        self.added = []

    async def execute(self, statement):
        self.executed.append(statement)

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        return None


def test_issue_stores_only_hash_and_invalidates_previous_tokens():
    session = _CaptureSession()
    repository = EmailTokenRepository(session)

    raw_token = asyncio.run(
        repository.issue(user_id=7, purpose=PURPOSE_VERIFY_EMAIL, ttl_minutes=60)
    )
    record = session.added[0]

    assert record.token_hash == hash_token(raw_token)
    assert record.token_hash != raw_token
    assert len(record.token_hash) == 64
    assert record.expires_at > datetime.now(timezone.utc)
    # 签发新令牌前会先把同用户同用途的旧令牌标记为已使用
    assert len(session.executed) == 1
