from fastapi.testclient import TestClient

from app.main import app


def test_health():
    reply = TestClient(app).get("/health")
    assert reply.status_code == 200
    assert reply.json() == {"status": "ok"}
