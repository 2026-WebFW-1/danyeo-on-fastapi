import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

UNREACHABLE_DATABASE_URL = "postgresql://nobody:nobody@127.0.0.1:1/nothing"


def test_live는_서버가_떠_있으면_200이다():
    # given
    client = TestClient(app)

    # when
    response = client.get("/health/live")

    # then
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_DB에_닿지_않아도_live는_200이다(monkeypatch):
    # given
    monkeypatch.setattr(settings, "database_url", UNREACHABLE_DATABASE_URL)
    client = TestClient(app)

    # when
    response = client.get("/health/live")

    # then
    assert response.status_code == 200


def test_DB에_닿지_않으면_ready는_503이다(monkeypatch):
    # given
    monkeypatch.setattr(settings, "database_url", UNREACHABLE_DATABASE_URL)
    client = TestClient(app)

    # when
    response = client.get("/health/ready")

    # then
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "db": "down"}


@pytest.mark.db
def test_DB가_떠_있으면_ready는_200이다():
    # given
    client = TestClient(app)

    # when
    response = client.get("/health/ready")

    # then
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "up"}
