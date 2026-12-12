import json

import pytest
from fastapi.testclient import TestClient

from saathi.api import create_app
from saathi.config import Settings

from .conftest import DEMO

KEY = {"X-Saathi-Key": "pk_demo_123"}
ADMIN = {"Authorization": "Bearer test-admin"}


@pytest.fixture
def client(tmp_path):
    s = Settings(_env_file=None, data_dir=tmp_path, refresh_hour_ist=-1, admin_token="test-admin",
                 rate_limit_per_min=600)
    app = create_app(s)
    app.state.svc.pipeline.import_dir(DEMO)
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/healthz").json()
    assert r["ok"] and r["index_version"] == 1 and r["llm"] == "offline"


def test_chat_requires_key(client):
    assert client.post("/v1/chat", json={"message": "hi"}).status_code == 401


def test_chat_json(client):
    r = client.post("/v1/chat", headers=KEY, json={"message": "What are the FD interest rates?", "stream": False})
    body = r.json()
    assert r.status_code == 200 and body["outcome"] == "answered" and body["citations"]
    assert body["session_id"]


def test_chat_stream_events(client):
    with client.stream("POST", "/v1/chat", headers=KEY, json={"message": "How do I block a lost card?"}) as r:
        raw = "".join(r.iter_text())
    events = [line.split(": ", 1)[1] for line in raw.splitlines() if line.startswith("event: ")]
    assert events[0] == "meta" and events[-1] == "done" and "citations" in events and "delta" in events
    text = "".join(json.loads(line[6:]) for line in raw.splitlines()
                   if line.startswith("data: ") and raw.splitlines()[raw.splitlines().index(line) - 1] == "event: delta")
    assert "Block" in text


def test_search(client):
    r = client.get("/v1/search", params={"q": "credit card annual fee"}, headers=KEY).json()
    assert r["results"][0]["url"].endswith("credit-cards")


def test_feedback_masks_pii(client):
    r = client.post("/v1/feedback", headers=KEY,
                    json={"session_id": "s", "message_id": "m", "rating": -1, "reason": "my otp is 123456"})
    assert r.json()["ok"]
    row = client.app.state.svc.db.one("SELECT reason FROM feedback")
    assert "123456" not in row["reason"]


def test_rate_limit(tmp_path):
    s = Settings(_env_file=None, data_dir=tmp_path, refresh_hour_ist=-1, rate_limit_per_min=3)
    with TestClient(create_app(s)) as c:
        codes = [c.get("/v1/search", params={"q": "fd"}, headers=KEY).status_code for _ in range(8)]
    assert 429 in codes


def test_admin_requires_token(client):
    assert client.get("/admin/v1/status").status_code == 401


def test_admin_status_conflicts_and_rollback(client):
    st = client.get("/admin/v1/status", headers=ADMIN).json()
    assert st["pages"] == len(list(DEMO.glob("*.html"))) and st["open_conflicts"] >= 1 and st["paid_calls_allowed"] is False
    conf = client.get("/admin/v1/conflicts", headers=ADMIN).json()["conflicts"]
    assert conf[0]["detail"]["attribute"] == "interest rate"
    assert client.post("/admin/v1/rollback", headers=ADMIN).status_code == 409  # only one version so far
    client.post("/admin/v1/import", headers=ADMIN, json={"path": str(DEMO)})
    assert client.post("/admin/v1/rollback", headers=ADMIN).json()["live"] == 1


def test_config_versions_and_rollback(client):
    # one admin only: changes are self-approved (and recorded as such); 100% skips the canary
    client.put("/admin/v1/config", headers=ADMIN, json={"body": {"brandColor": "#111111"}, "canary_percent": 100})
    client.put("/admin/v1/config", headers=ADMIN, json={"body": {"brandColor": "#222222"}, "canary_percent": 100})
    assert client.get("/v1/config", headers=KEY).json()["brandColor"] == "#222222"
    client.post("/admin/v1/config/rollback", headers=ADMIN)
    assert client.get("/v1/config", headers=KEY).json()["brandColor"] == "#111111"


def test_widget_is_served_minified_gzipped_and_cacheable(client):
    r = client.get("/widget/v1/widget.js", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"
    assert r.text.startswith("/*! AU Saathi widget")  # the minified build, not the source
    assert client.get("/widget/v1/widget.js", headers={"If-None-Match": r.headers["etag"]}).status_code == 304


def test_minified_widget_is_built_from_the_current_source():
    """Fails when widget.js was edited without rebuilding: run `npm run build` in widget/."""
    import hashlib
    from saathi.api import STATIC
    src = hashlib.sha256((STATIC / "widget.js").read_bytes()).hexdigest()
    assert f"source sha256:{src}" in (STATIC / "widget.min.js").read_text()[:200]


def test_stale_minified_widget_falls_back_to_source(tmp_path, monkeypatch):
    import saathi.api as api
    (tmp_path / "widget.js").write_text("/* readable */ var a = 1;")
    (tmp_path / "widget.min.js").write_text("/*! AU Saathi widget | source sha256:old */var a=2;")
    monkeypatch.setattr(api, "STATIC", tmp_path)
    monkeypatch.setattr(api, "_WIDGET", {})
    assert api.widget_bundle()[0].startswith(b"/* readable */")


def test_a_thumbs_down_puts_the_masked_question_and_answer_in_the_review_queue(client):
    H = {"X-Saathi-Key": "pk_demo_123", "Origin": "http://localhost:8000"}
    A = {"Authorization": "Bearer test-admin"}
    r = client.post("/v1/chat", headers=H, json={"message": "What is the FD rate? my phone is 9876543210",
                                                 "session_id": "rq1", "stream": False}).json()
    up = client.post("/v1/chat", headers=H, json={"message": "What documents do I need?", "session_id": "rq2",
                                                  "stream": False}).json()
    client.post("/v1/feedback", headers=H, json={"session_id": "rq1", "message_id": r["id"], "rating": -1,
                                                 "reason": "wrong rate"})
    client.post("/v1/feedback", headers=H, json={"session_id": "rq2", "message_id": up["id"], "rating": 1})
    items = client.get("/admin/v1/review", headers=A).json()["items"]
    assert len(items) == 1 and items[0]["reason"] == "wrong rate"
    assert "9876543210" not in items[0]["question"] and items[0]["answer"] == r["text"]
    assert client.post(f"/admin/v1/review/{items[0]['id']}", headers=A, json={"status": "fixed"}).json()["ok"]
    assert client.get("/admin/v1/review", headers=A).json()["items"] == []
    assert client.get("/v1/chat", headers=H).status_code in (404, 405)  # no public read of the queue
    assert client.get("/admin/v1/review").status_code in (401, 403)
