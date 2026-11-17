import pytest

from app.seed_demo import seed_demo_database
from app.database import _prepare_sqlite_parent


def test_health_endpoint_returns_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_database_path_parent_directory_is_created(tmp_path):
    database_file = tmp_path / "nested" / "persistent" / "senimdi.db"
    _prepare_sqlite_parent(f"sqlite:///{database_file.as_posix()}")
    assert database_file.parent.is_dir()


def test_demo_seed_is_fictional_and_idempotent(tmp_path):
    path = tmp_path / "senimdi-demo.db"
    first = seed_demo_database(path)
    second = seed_demo_database(path)
    assert first == {"created": True, "clients": 3, "leads": 3, "tasks": 3}
    assert second == {"created": False, "clients": 3, "leads": 3, "tasks": 3}


def test_demo_seed_refuses_configured_database(monkeypatch, tmp_path):
    from app import seed_demo

    monkeypatch.setattr(seed_demo.settings, "database_url", f"sqlite:///{(tmp_path / 'senimdi-demo.db').as_posix()}")
    with pytest.raises(ValueError, match="Refusing"):
        seed_demo_database(tmp_path / "senimdi-demo.db")
