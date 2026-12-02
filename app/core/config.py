from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Recorda API"
    environment: str = "development"
    debug: bool = True
    version: str = "0.1.0"
    database_url: str = (
        "postgresql+psycopg://postgres:postgres@localhost:5432/postgres?sslmode=require"
    )
    cors_origins: str = "http://localhost:8081,http://127.0.0.1:8081"
    access_token_secret_key: str | None = None
    access_token_expire_minutes: int = 60 * 24 * 30
    password_hash_iterations: int = 210_000
    seed_user_password: str = "User@1234"
    seed_admin_password: str = "Admin@1234"
    deezer_base_url: str = "https://api.deezer.com"
    deezer_timeout_seconds: float = 5.0
    # Liga as rotas de Trends. Desligado, elas respondem 404 e o app esconde a área.
    trends_enabled: bool = False


settings = Settings()
