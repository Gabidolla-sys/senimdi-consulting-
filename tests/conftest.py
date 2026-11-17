import pytest
from contextlib import asynccontextmanager
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.services.conversation_service import sessions
from app.services.lead_service import reset_lead_submission_limits
from app import telegram


@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(engine)
    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = override_db
    @asynccontextmanager
    async def no_lifespan(_app):
        yield
    monkeypatch.setattr(app.router, "lifespan_context", no_lifespan)
    monkeypatch.setattr(settings, "manager_password", "test-secret")
    monkeypatch.setattr(settings, "openai_api_key", "")
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    monkeypatch.setattr(settings, "telegram_chat_id", "")
    monkeypatch.setattr(telegram.httpx, "post", lambda *args, **kwargs: pytest.fail("Telegram should be disabled in baseline tests"))
    sessions.clear()
    reset_lead_submission_limits()
    with TestClient(app) as test_client:
        test_client.db_session_factory = TestingSession
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def manager_headers():
    return {"X-Manager-Password": "test-secret"}
