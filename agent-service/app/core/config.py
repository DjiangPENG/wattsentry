from pathlib import Path

from pydantic import Field, computed_field, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict

# 以当前文件为基准，找向上2级的父目录，也就是项目的根目录
APP_ROOT = Path(__file__).resolve().parents[2]

class EnvSettings(BaseSettings):
    """公共settings，配置.env文件位置"""
    # SettingsConfigDict 是 pydantic-settings 的配置项：指定去哪个文件读配置
    model_config = SettingsConfigDict(
        env_file=(APP_ROOT / ".env",),  # 统一读取项目根目录下的 .env
        env_file_encoding="utf-8",
        extra="ignore",  # settings中未定义的字段被忽略
    )

class AppSettings(EnvSettings):
    """应用相关设置"""
    # alias 表示这个字段对应 .env 里的哪个变量名；default 是缺省值
    name: str = Field(alias="APP_NAME")
    host: str = Field(alias="APP_HOST", default="127.0.0.1")
    port: int = Field(alias="APP_PORT", default=8300)
    debug: bool = Field(alias="APP_DEBUG", default=True, description="是否开启FastAPI的DEBUG模式")

class DatabaseSettings(EnvSettings):
    """数据库相关设置"""
    host: str = Field(alias="DB_HOST", default="localhost")
    port: int = Field(alias="DB_PORT", default=5433)
    name: str = Field(alias="DB_NAME", default="wattsentry")
    user: str = Field(alias="DB_USER", default="wattsentry")
    password: str = Field(alias="DB_PASSWORD")
    echo: bool = Field(alias="DB_ECHO", default=False)  # 为 True 时打印每条执行的 SQL，调试用
    pool_size: int = Field(alias="DB_POOL_SIZE", default=10)  # 连接池常驻连接数
    max_overflow: int = Field(alias="DB_MAX_OVERFLOW", default=10)  # 高峰期允许临时超出 pool_size 的连接数
    pool_recycle: int = Field(alias="DB_POOL_RECYCLE", default=1800)  # 连接回收秒数，防止被数据库单方面断开

    def build_url(self, scheme: str) -> str:
        # path=self.name：连接串里带上数据库名，例如 .../wattsentry
        return PostgresDsn.build(
            scheme=scheme,
            host=self.host,
            port=self.port,
            username=self.user,
            password=self.password,
            path=self.name,
        ).encoded_string()

    @computed_field
    @property
    def url(self) -> str:
        # 业务库连接串：用 asyncpg 驱动（SQLAlchemy 异步引擎用）
        return self.build_url("postgresql+asyncpg")

    @computed_field
    @property
    def checkpoint_url(self) -> str:
        # checkpointer 连接串：psycopg 驱动（LangGraph 的 Postgres 实现用）
        return self.build_url("postgresql")

class LLMSettings(EnvSettings):
    """模型相关配置"""
    api_key: str = Field(alias="DEEPSEEK_API_KEY")
    chat_model: str = Field(alias="CHAT_MODEL", default="deepseek-v4-flash")
    base_url: str = Field(
        alias="BASE_URL",
        default="https://api.deepseek.com",
    )
    suggestion_enabled: bool = Field(alias="CHAT_SUGGESTION_ENABLED", default=True)

class LoggingSettings(EnvSettings):
    """日志相关配置"""
    level: str = Field(alias="LOGGING_LEVEL", default="INFO") # 可选值：DEBUG、INFO、WARNING、ERROR、CRITICAL

class AuthSettings(EnvSettings):
    """认证与会话相关配置"""
    jwt_secret: str = Field(alias="JWT_SECRET", min_length=32)
    jwt_algorithm: str = Field(alias="JWT_ALGORITHM", default="HS256")
    jwt_expire_minutes: int = Field(alias="JWT_EXPIRE_MINUTES", default=720)
    cookie_secure: bool = Field(alias="COOKIE_SECURE", default=True)
    cookie_samesite: str = Field(alias="COOKIE_SAMESITE", default="lax")
    allowed_origins: str = Field(alias="ALLOWED_ORIGINS", default="")
    registration_invite_code: str | None = Field(alias="REGISTRATION_INVITE_CODE", default=None)
    registration_rate_limit: int = Field(alias="REGISTRATION_RATE_LIMIT", default=3)
    registration_rate_window_minutes: int = Field(alias="REGISTRATION_RATE_WINDOW_MINUTES", default=60)
    login_failure_limit: int = Field(alias="LOGIN_FAILURE_LIMIT", default=5)
    login_failure_window_minutes: int = Field(alias="LOGIN_FAILURE_WINDOW_MINUTES", default=15)
    email_verification_interval_seconds: int = Field(
        alias="EMAIL_VERIFICATION_INTERVAL_SECONDS", default=300
    )
    password_reset_email_limit: int = Field(alias="PASSWORD_RESET_EMAIL_LIMIT", default=3)
    password_reset_email_window_minutes: int = Field(
        alias="PASSWORD_RESET_EMAIL_WINDOW_MINUTES", default=60
    )
    password_reset_ip_limit: int = Field(alias="PASSWORD_RESET_IP_LIMIT", default=10)

    @computed_field
    @property
    def allowed_origin_list(self) -> list[str]:
        # 逗号分隔的 Origin 白名单；为空时不校验 Origin，仅用于本地开发
        return [item.strip() for item in self.allowed_origins.split(",") if item.strip()]


class EmailSettings(EnvSettings):
    """事务邮件相关配置"""
    provider: str = Field(alias="EMAIL_PROVIDER", default="log")
    app_base_url: str = Field(alias="APP_BASE_URL", default="http://127.0.0.1:5173")
    verify_ttl_minutes: int = Field(alias="EMAIL_VERIFY_TTL_MINUTES", default=1440)
    reset_ttl_minutes: int = Field(alias="PASSWORD_RESET_TTL_MINUTES", default=30)
    tencent_region: str = Field(alias="TENCENT_SES_REGION", default="")
    tencent_secret_id: str = Field(alias="TENCENT_SES_SECRET_ID", default="")
    tencent_secret_key: str = Field(alias="TENCENT_SES_SECRET_KEY", default="")
    tencent_from_address: str = Field(alias="TENCENT_SES_FROM_ADDRESS", default="")
    tencent_template_verify: str = Field(alias="TENCENT_SES_TEMPLATE_VERIFY", default="")
    tencent_template_reset: str = Field(alias="TENCENT_SES_TEMPLATE_RESET", default="")

    def missing_tencent_fields(self) -> list[str]:
        required = {
            "TENCENT_SES_REGION": self.tencent_region,
            "TENCENT_SES_SECRET_ID": self.tencent_secret_id,
            "TENCENT_SES_SECRET_KEY": self.tencent_secret_key,
            "TENCENT_SES_FROM_ADDRESS": self.tencent_from_address,
            "TENCENT_SES_TEMPLATE_VERIFY": self.tencent_template_verify,
            "TENCENT_SES_TEMPLATE_RESET": self.tencent_template_reset,
        }
        return [name for name, value in required.items() if not value.strip()]

class RAGSettings(EnvSettings):
    """RAG相关配置"""
    mineru_token: str = Field(alias="MINERU_TOKEN")
    milvus_host: str = Field(alias="MILVUS_HOST", default="127.0.0.1")
    milvus_port: int = Field(alias="MILVUS_PORT", default=19530)
    collection: str = Field(alias="RAG_COLLECTION", default="wattsentry_docs")
    retrieve_timeout: int = Field(alias="RAG_RETRIEVE_TIMEOUT", default=30)  # 单次检索超时秒数
    embedding_model: str = Field(alias="RAG_EMBEDDING_MODEL", default="Qwen/Qwen3-Embedding-0.6B")
    embedding_device: str = Field(alias="RAG_EMBEDDING_DEVICE", default="cuda")
    hf_endpoint: str | None = Field(alias="HF_ENDPOINT", default=None)  # 模型下载镜像
    hf_offline: bool = Field(alias="HF_OFFLINE", default=False)  # 为 True 时只使用本地缓存，不访问镜像
    recall_k_dense: int = Field(alias="RAG_RECALL_K_DENSE", default=30)  # dense 路召回条数
    recall_k_sparse: int = Field(alias="RAG_RECALL_K_SPARSE", default=30)  # 稀疏路召回条数
    rrf_k: int = Field(alias="RAG_RRF_K", default=60)  # RRF 平滑常数
    rrf_dense_weight: float = Field(alias="RAG_RRF_DENSE_WEIGHT", default=1.0)
    rrf_sparse_weight: float = Field(alias="RAG_RRF_SPARSE_WEIGHT", default=1.0)
    rrf_sparse_enabled: bool = Field(alias="RAG_RRF_SPARSE_ENABLED", default=True)
    rrf_rerank_enabled: bool = Field(alias="RAG_RRF_RERANK_ENABLED", default=True)
    rrf_rerank_model: str = Field(alias="RAG_RRF_RERANK_MODEL", default="gte-rerank-v2")
    dashscope_api_key: str | None = Field(alias="DASHSCOPE_API_KEY", default=None)
    max_tokens: int = Field(alias="RAG_MAX_TOKENS", default=32768)
    reserve_tokens: int = Field(alias="RAG_RESERVE_TOKENS", default=2048)
    query_concurrency: int = Field(alias="RAG_QUERY_CONCURRENCY", default=2)  # 同时编码的 query 数上限
    warmup_on_startup: bool = Field(alias="RAG_WARMUP_ON_STARTUP", default=False)  # 启动时后台预热

    @property
    def recall_k(self) -> dict[str, int]:
        return {"dense": self.recall_k_dense, "sparse": self.recall_k_sparse}

    @computed_field
    @property
    def milvus_url(self) -> str:
        # 计算字段：访问 settings.rag.milvus_url 时自动拼出 Milvus 服务地址
        return f"http://{self.milvus_host}:{self.milvus_port}"


class LangfuseSettings(EnvSettings):
    """Langfuse 可观测性配置"""
    tracing_enabled: bool = Field(alias="LANGFUSE_TRACING_ENABLED", default=False)
    public_key: str | None = Field(alias="LANGFUSE_PUBLIC_KEY", default=None)
    secret_key: str | None = Field(alias="LANGFUSE_SECRET_KEY", default=None)
    base_url: str = Field(alias="LANGFUSE_BASE_URL", default="http://localhost:3400")
    environment: str = Field(alias="LANGFUSE_ENVIRONMENT", default="development")
    sample_rate: float = Field(alias="LANGFUSE_SAMPLE_RATE", default=1.0, ge=0.0, le=1.0)
    prompt_label: str = Field(alias="LANGFUSE_PROMPT_LABEL", default="production")
    prompt_fetch_timeout_seconds: int = Field(
        alias="LANGFUSE_PROMPT_FETCH_TIMEOUT_SECONDS", default=3, ge=1, le=30
    )

    @property
    def enabled(self) -> bool:
        # 开关打开且密钥齐全时才向 Langfuse 发送数据
        return self.tracing_enabled and bool(self.public_key) and bool(self.secret_key)


class EvalSettings(EnvSettings):
    """回答质量评测配置"""
    judge_model: str = Field(alias="JUDGE_MODEL", default="deepseek-flash")
    deepseek_base_url: str = Field(
        alias="DEEPSEEK_BASE_URL", default="https://api.deepseek.com"
    )
    dashscope_embed_model: str = Field(
        alias="DASHSCOPE_EMBED_MODEL", default="text-embedding-v4"
    )
    dashscope_base_url: str = Field(
        alias="DASHSCOPE_BASE_URL",
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )


class Settings(BaseSettings):
    # 把四组配置挂到一个入口对象上，用到时写 settings.db.host 即可
    app: AppSettings = Field(default_factory=AppSettings)
    db: DatabaseSettings = Field(default_factory=DatabaseSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    email: EmailSettings = Field(default_factory=EmailSettings)
    rag: RAGSettings = Field(default_factory=RAGSettings)
    langfuse: LangfuseSettings = Field(default_factory=LangfuseSettings)
    eval: EvalSettings = Field(default_factory=EvalSettings)

# 项目启动直接初始化：整个项目共享这一个 settings 实例
settings = Settings()
