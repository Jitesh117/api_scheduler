from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    app_env: str = "development"
    log_level: str = "info"

    scheduler_poll_interval_seconds: int = 1
    scheduler_batch_size: int = 50

    max_concurrent_workers: int = 50

    scheduler_reaper_interval_seconds: int = 60
    scheduler_stuck_run_timeout_minutes: int = 5

    scheduler_skip_rate_warn_threshold: int = 5

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()