import pytest
from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app


@pytest.fixture()
def banco(tmp_path, monkeypatch):
    """Cada teste usa um arquivo SQLite novo e vazio."""
    monkeypatch.setenv("WORKHUB_DB", str(tmp_path / "teste.db"))
    init_db()


@pytest.fixture()
def client(banco):
    return TestClient(app)
