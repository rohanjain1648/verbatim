from fastapi.testclient import TestClient

from verbatim.api.main import app


def test_health():
    r = TestClient(app).get("/api/health")
    assert r.json() == {"status": "ok", "mode": "local"}
