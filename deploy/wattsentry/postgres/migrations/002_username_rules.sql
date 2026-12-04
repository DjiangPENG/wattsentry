-- 用户名唯一性改为大小写不敏感。
-- 幂等：可重复执行；存在仅大小写不同的重复用户名时会中止并提示。

BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM users GROUP BY lower(username) HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION '存在仅大小写不同的重复用户名，请先处理后再建立唯一索引';
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_users_username_lower ON users (lower(username));

COMMIT;
