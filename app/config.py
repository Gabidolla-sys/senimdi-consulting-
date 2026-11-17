"""Environment-backed application settings."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _database_url() -> str:
    # DATABASE_URL remains supported for existing deployments. DATABASE_PATH
    # is the simpler SQLite configuration used by Render's persistent disk.
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return database_url
    database_path = os.getenv("DATABASE_PATH")
    if database_path:
        return f"sqlite:///{Path(database_path).expanduser().as_posix()}"
    return f"sqlite:///{(ROOT_DIR / 'data' / 'senimdi.db').as_posix()}"


class Settings:
    database_url = _database_url()
    openai_api_key = os.getenv("OPENAI_API_KEY", "")
    openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    manager_password = os.getenv("MANAGER_PASSWORD", "")
    telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    # Reserved for a future signed-session implementation; authentication does
    # not currently use this setting.
    session_secret = os.getenv("SESSION_SECRET", "")
    knowledge_base_path = ROOT_DIR / "data" / "knowledge_base.json"


settings = Settings()
