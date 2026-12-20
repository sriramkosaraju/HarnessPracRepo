from fastapi.testclient import TestClient

from app.main import MESSAGES, app

client = TestClient(app)


def test_message():
    r = client.get("/message")
    assert r.status_code == 200
    assert r.json()["message"] in MESSAGES


def test_healthz():
    assert client.get("/healthz").json() == {"status": "ok"}
