from pathlib import Path
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]
BACKEND = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ROOT / ".env"), extra="ignore")

    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "recare360_db"
    DB_USER: str = "postgres"
    DB_PASSWORD: str = ""
    JWT_SECRET: str
    JWT_EXPIRE_MINUTES: int = 480
    SEED_USER_PASSWORD: str = ""
    LLM_PROVIDER: str = "none"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-5-5"
    OLLAMA_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1"
    # Patient reminder channels (all optional; a channel with missing settings is reported as "not configured")
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_FROM_NUMBER: str = ""
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    SMTP_STARTTLS: bool = True
    DEMO_CONTACT_PHONE: str = ""
    DEMO_CONTACT_EMAIL: str = ""
    HOSPITAL_NAME: str = "ReCare 360"
    CORS_ORIGINS: str = "http://localhost:5173"
    ARTIFACT_DIR: str = str(BACKEND / "artifacts")
    DATA_DIR: str = str(BACKEND / "data")

    def database_url(self, db: str | None = None) -> str:
        return (
            f"postgresql+psycopg://{quote_plus(self.DB_USER)}:{quote_plus(self.DB_PASSWORD)}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{db or self.DB_NAME}"
        )


settings = Settings()
