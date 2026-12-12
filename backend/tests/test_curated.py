"""Curated answers: proposed by one admin, approved by another, checked against their source pages."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from saathi.api import create_app
from saathi.config import Settings
from saathi.db import DB
from saathi.index.embeddings import LocalEmbedder
from saathi.index.store import IndexStore
from saathi.ingest.pipeline import CrawlPipeline

DEMO = Path(__file__).resolve().parent.parent / "demo_corpus"
KEY = {"X-Saathi-Key": "pk_demo_123"}
ASHA, RAVI = {"Authorization": "Bearer asha-token"}, {"Authorization": "Bearer ravi-token"}
ANSWER = "The home loan processing fee is up to 1% of the loan amount plus GST."


@pytest.fixture
def setup(tmp_path):
    s = Settings(_env_file=None, data_dir=tmp_path, refresh_hour_ist=-1, admin_token="",
                 admin_users={"asha": "asha-token", "ravi": "ravi-token"}, rate_limit_per_min=6000)
    db = DB(s.db_path)
    CrawlPipeline(s, db, IndexStore(db, LocalEmbedder())).import_dir(DEMO)
    url = db.one("SELECT url FROM pages WHERE text LIKE '%processing fee is up to 1%'")["url"]
    with TestClient(create_app(s)) as c:
        yield c, db, url


def ask(c, q, sid):
    return c.post("/v1/chat", headers=KEY, json={"message": q, "session_id": sid, "stream": False}).json()


def propose(c, url, **kw):
    body = {"question": "What is the home loan processing fee?", "answers": {"en": ANSWER},
            "sources": [url], "phrasings": ["home loan processing charges"]} | kw
    return c.post("/admin/v1/curated", headers=ASHA, json=body)


def test_an_approved_answer_is_served_for_any_wording_with_its_source(setup):
    c, _, url = setup
    cid = propose(c, url).json()["id"]
    assert not ask(c, "What is the home loan processing fee?", "s0").get("curated")   # not before approval
    assert c.post(f"/admin/v1/curated/{cid}/approve", headers=RAVI).status_code == 200
    for i, q in enumerate(["What is the home loan processing fee?", "home loan processing fees",
                           "home loan processing charges"]):
        a = ask(c, q, f"s{i + 1}")
        assert a["curated"] and a["text"].startswith(ANSWER) and a["citations"][0]["url"] == url
    other = ask(c, "What is the personal loan processing fee?", "s9")    # another product: normal search
    assert not other.get("curated")


def test_the_author_cannot_approve_their_own_answer(setup):
    c, _, url = setup
    cid = propose(c, url).json()["id"]
    assert c.post(f"/admin/v1/curated/{cid}/approve", headers=ASHA).status_code == 403


def test_numbers_must_be_on_the_source_pages(setup):
    c, _, url = setup
    cid = propose(c, url, answers={"en": "The home loan processing fee is 0.25% of the loan amount."}).json()["id"]
    r = c.post(f"/admin/v1/curated/{cid}/approve", headers=RAVI)
    assert r.status_code == 422 and "0.25%" in r.json()["detail"]


def test_an_answer_stops_being_served_when_its_source_page_changes(setup):
    c, db, url = setup
    cid = propose(c, url).json()["id"]
    c.post(f"/admin/v1/curated/{cid}/approve", headers=RAVI)
    db.execute("UPDATE pages SET text = text || ' Processing fee revised to 0.5%.' WHERE url=?", (url,))
    assert not ask(c, "What is the home loan processing fee?", "s1").get("curated")
    row = [a for a in c.get("/admin/v1/curated", headers=ASHA).json()["answers"] if a["id"] == cid][0]
    assert row["status"] == "stale"


def test_sources_must_be_indexed_pages(setup):
    c, _, _ = setup
    r = propose(c, "https://elsewhere.example/fees")
    assert r.status_code == 422 and "not in the index" in r.json()["detail"]


def test_a_number_from_elsewhere_on_the_page_is_not_enough(setup):
    c, _, url = setup
    # "30 years" is on the page, but about the loan tenure, not the processing fee
    cid = propose(c, url, answers={"en": "The home loan processing fee is waived for 30 years."}).json()["id"]
    r = c.post(f"/admin/v1/curated/{cid}/approve", headers=RAVI)
    assert r.status_code == 422 and "same topic" in r.json()["detail"]


def test_with_one_admin_a_refused_answer_is_not_kept(tmp_path):
    s = Settings(_env_file=None, data_dir=tmp_path, refresh_hour_ist=-1, admin_token="solo-token", rate_limit_per_min=6000)
    db = DB(s.db_path)
    CrawlPipeline(s, db, IndexStore(db, LocalEmbedder())).import_dir(DEMO)
    url = db.one("SELECT url FROM pages WHERE text LIKE '%processing fee is up to 1%'")["url"]
    solo = {"Authorization": "Bearer solo-token"}
    with TestClient(create_app(s)) as c:
        bad = {"question": "home loan processing fee", "answers": {"en": "It is 0.25%."}, "sources": [url]}
        assert c.post("/admin/v1/curated", headers=solo, json=bad).status_code == 422
        good = bad | {"answers": {"en": ANSWER}}
        assert c.post("/admin/v1/curated", headers=solo, json=good).status_code == 200
        assert [a["status"] for a in c.get("/admin/v1/curated", headers=solo).json()["answers"]] == ["approved"]
