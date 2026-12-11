"""Config changes: second-admin approval, canary release, promotion and rollback."""
import pytest
from fastapi.testclient import TestClient

from saathi.api import create_app
from saathi.config import Settings

KEY = {"X-Saathi-Key": "pk_demo_123"}
ASHA, RAVI = {"Authorization": "Bearer asha-token"}, {"Authorization": "Bearer ravi-token"}


@pytest.fixture
def client(tmp_path):
    s = Settings(_env_file=None, data_dir=tmp_path, refresh_hour_ist=-1, admin_token="",
                 admin_users={"asha": "asha-token", "ravi": "ravi-token"}, rate_limit_per_min=6000)
    with TestClient(create_app(s)) as c:
        yield c


def visitor_config(c, visitor):
    return c.get("/v1/config", headers=KEY | {"X-Saathi-Visitor": visitor}).json()


def test_change_waits_for_a_different_admin(client):
    v = client.put("/admin/v1/config", headers=ASHA, json={"body": {"title": "Saathi"}, "canary_percent": 100}).json()
    assert v["status"] == "pending" and v["author"] == "asha"
    assert "title" not in visitor_config(client, "x")           # nothing changes before approval
    r = client.post(f"/admin/v1/config/{v['id']}/approve", headers=ASHA)
    assert r.status_code == 403                                   # not by its own author
    live = client.post(f"/admin/v1/config/{v['id']}/approve", headers=RAVI).json()
    assert live["status"] == "live" and live["approved_by"] == "ravi"
    assert visitor_config(client, "x")["title"] == "Saathi"


def test_canary_reaches_about_its_share_and_sticks(client):
    v = client.put("/admin/v1/config", headers=ASHA, json={"body": {"title": "New"}, "canary_percent": 20}).json()
    assert client.post(f"/admin/v1/config/{v['id']}/approve", headers=RAVI).json()["status"] == "canary"
    seen = [visitor_config(client, f"visitor-{i}").get("title") == "New" for i in range(500)]
    assert 0.14 < sum(seen) / len(seen) < 0.26                   # about 20%
    assert all(visitor_config(client, f"visitor-{i}").get("title") == "New" for i in range(500) if seen[i])  # sticky
    assert "title" not in client.get("/v1/config", headers=KEY).json()   # no visitor id: the live version


def test_promote_and_rollback(client):
    v = client.put("/admin/v1/config", headers=ASHA, json={"body": {"title": "New"}, "canary_percent": 10}).json()
    client.post(f"/admin/v1/config/{v['id']}/approve", headers=RAVI)
    assert client.post("/admin/v1/config/rollback", headers=ASHA).json() == {"rolled_back": v["id"]}
    assert all(visitor_config(client, f"v{i}").get("title") is None for i in range(100))   # withdrawn for everyone

    v = client.put("/admin/v1/config", headers=ASHA, json={"body": {"title": "Newer"}, "canary_percent": 10}).json()
    client.post(f"/admin/v1/config/{v['id']}/approve", headers=RAVI)
    live = client.post(f"/admin/v1/config/{v['id']}/promote", headers=ASHA).json()
    assert live["status"] == "live" and live["promoted_by"] == "asha"
    assert all(visitor_config(client, f"v{i}")["title"] == "Newer" for i in range(100))   # everyone


def test_one_canary_at_a_time_and_reject(client):
    a = client.put("/admin/v1/config", headers=ASHA, json={"body": {"title": "A"}}).json()
    client.post(f"/admin/v1/config/{a['id']}/approve", headers=RAVI)
    b = client.put("/admin/v1/config", headers=ASHA, json={"body": {"title": "B"}}).json()
    assert client.post(f"/admin/v1/config/{b['id']}/approve", headers=RAVI).status_code == 409
    assert client.post(f"/admin/v1/config/{b['id']}/reject", headers=RAVI).json()["status"] == "rejected"


def test_invalid_settings_are_refused(client):
    for body in ({"brandColor": "#FFE08A"}, {"brandColor": "purple"}, {"unknownKey": 1}, {"title": "x" * 41}):
        assert client.put("/admin/v1/config", headers=ASHA, json={"body": body}).status_code == 422, body


def test_unknown_admin_token_is_refused(client):
    assert client.get("/admin/v1/config", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/admin/v1/whoami", headers=RAVI).json()["admin"] == "ravi"
