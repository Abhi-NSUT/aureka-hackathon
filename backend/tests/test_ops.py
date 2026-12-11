"""Operations dashboard figures, content-gap report and Prometheus metrics."""
import pytest
from fastapi.testclient import TestClient

from saathi.api import create_app
from saathi.config import Settings

from .conftest import DEMO

KEY = {"X-Saathi-Key": "pk_demo_123"}
ADMIN = {"Authorization": "Bearer test-admin"}


def make(tmp_path, **kw):
    s = Settings(_env_file=None, data_dir=tmp_path, refresh_hour_ist=-1, admin_token="test-admin",
                 **({"rate_limit_per_min": 6000} | kw))
    app = create_app(s)
    app.state.svc.pipeline.import_dir(DEMO)
    return app


@pytest.fixture
def client(tmp_path):
    with TestClient(make(tmp_path), raise_server_exceptions=False) as c:
        yield c


def ask(c, q, sid="s"):
    return c.post("/v1/chat", headers=KEY, json={"message": q, "session_id": sid, "stream": False}).json()


def test_dashboard_counts_outcomes_languages_and_feedback(client):
    a = ask(client, "What is the personal loan interest rate?")
    ask(client, "पर्सनल लोन की ब्याज दर क्या है?", "h")
    ask(client, "Do you offer education loans?", "x")
    client.post("/v1/feedback", headers=KEY, json={"session_id": "s", "message_id": a["id"], "rating": -1})
    m = client.get("/admin/v1/metrics?hours=24", headers=ADMIN).json()
    t = m["totals"]
    assert t["chats"] == 3 and t["thumbs_down"] == 1 and t["p95_ms"] is not None and t["cached_rate"] == 0
    assert t["not_found_rate"] == pytest.approx(1 / 3, abs=0.01)
    langs = {r["lang"]: r for r in m["by_lang"]}
    assert set(langs) == {"en", "hi"} and langs["en"]["thumbs_down_rate"] == 1.0  # feedback joined to its answer
    assert len(m["series"]) >= 24 and sum(b["chats"] for b in m["series"]) == 3


def test_content_gaps_keep_keywords_not_text(client):
    for sid in ("a", "b"):
        ask(client, "Do you offer education loans?", sid)
    ask(client, "my account 123456789012, do you give two-wheeler loans?", "c")
    gaps = client.get("/admin/v1/gaps", headers=ADMIN).json()["gaps"]
    top = gaps[0]
    assert top["subject"] == "education" and top["n"] == 2 and "education loan" in top["examples"]
    stored = str(client.app.state.svc.db.all("SELECT * FROM content_gaps"))
    assert "123456789012" not in stored and "my account" not in stored and "offer" not in stored
    assert any(g["subject"] == "wheeler" for g in gaps)  # numbers and masking placeholders dropped
    assert "removed" not in stored.lower()
    client.post("/admin/v1/gaps/handled", headers=ADMIN, json={"subject": "education"})
    assert all(g["subject"] != "education" for g in client.get("/admin/v1/gaps", headers=ADMIN).json()["gaps"])


def test_answered_and_routed_questions_are_not_gaps(client):
    ask(client, "What is the personal loan interest rate?")
    ask(client, "What is my balance?")
    assert client.get("/admin/v1/gaps", headers=ADMIN).json()["gaps"] == []


def test_errors_and_rate_limit_refusals_are_counted(tmp_path, monkeypatch):
    app = make(tmp_path, rate_limit_per_min=6)
    with TestClient(app, raise_server_exceptions=False) as c:
        for i in range(8):
            ask(c, "hi", f"r{i}")
        monkeypatch.setattr(app.state.svc.engine, "answer", lambda *a, **k: 1 / 0)
        c.app.state.svc.limiter.allow = lambda key: (True, 0.0)
        assert c.post("/v1/chat", headers=KEY, json={"message": "x", "stream": False}).status_code == 500
        t = c.get("/admin/v1/metrics", headers=ADMIN).json()["totals"]
        assert t["rate_limited"] >= 1 and t["errors"] == 1


def test_prometheus_endpoint_needs_admin(client):
    ask(client, "What is the personal loan interest rate?")
    assert client.get("/metrics").status_code == 401
    text = client.get("/metrics", headers=ADMIN).text
    assert 'saathi_chats_total{outcome="answered",lang="en"} 1' in text and "saathi_index_pages 17" in text
