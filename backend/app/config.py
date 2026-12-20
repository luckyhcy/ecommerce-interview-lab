from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./ecommerce.db"
    redis_url: str = "redis://localhost:6379/0"
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    session_ttl_seconds: int = 7 * 24 * 3600
    order_timeout_seconds: int = 15 * 60
    pay_compensate_seconds: int = 30
    wechat_sign_key: str = "mock-wechat-key"
    admin_token: str = "dev-admin"
    auto_seed: bool = True
    outbox_poller: bool = True
    commission_rate_bp: int = 1000  # 10% = 1000 个基点
    product_cache_ttl: int = 60
    seckill_default_limit: int = 2000


settings = Settings()
