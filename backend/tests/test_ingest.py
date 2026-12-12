import asyncio

import httpx

from saathi.ingest.chunker import chunk_sections
from saathi.ingest.extract import extract_html
from saathi.ingest.facts import extract_facts, find_conflicts
from saathi.ingest.sitemap import UrlPolicy, normalize_url, parse_sitemap

from .conftest import DEMO, HOST, site_handler


def test_normalize_url_strips_tracking_and_trailing_slash():
    assert normalize_url("HTTP://WWW.Bank.test/fd/?utm_source=x&b=2&a=1#top") == "https://www.bank.test/fd?a=1&b=2"
    assert normalize_url("https://www.bank.test/") == "https://www.bank.test/"


def test_url_policy():
    pol = UrlPolicy(["www.bank.test"], [r"/login"])
    assert pol.allowed("https://www.bank.test/savings")[0]
    assert not pol.allowed("https://evil.test/savings")[0]
    assert not pol.allowed("https://www.bank.test/login")[0]


def test_parse_sitemap_index_and_urlset():
    pages, children = parse_sitemap("<sitemapindex><sitemap><loc>https://x/a.xml</loc></sitemap></sitemapindex>")
    assert children == ["https://x/a.xml"] and pages == []
    pages, _ = parse_sitemap("<urlset><url><loc>https://x/p</loc><lastmod>2026-01-01</lastmod></url></urlset>")
    assert pages[0].url == "https://x/p" and pages[0].lastmod == "2026-01-01"


def test_extract_drops_boilerplate_and_keeps_table_rows():
    html = (DEMO / "fixed-deposit.html").read_text()
    page = extract_html(html)
    text = page.text
    assert page.title == "Fixed Deposit"
    assert "cookies" not in text.lower() and "analytics" not in text and "All rights reserved" not in text
    assert "Tenure: 1 year | Interest rate (General): 7.25% | Interest rate (Senior citizen): 7.75%" in text
    assert page.canonical == "https://demo-bank.example/fixed-deposit"


def test_hindi_page_language():
    assert extract_html((DEMO / "bachat-khata.html").read_text()).lang == "hi"


def test_chunks_respect_size_and_carry_tables_whole_rows():
    page = extract_html((DEMO / "fixed-deposit.html").read_text())
    chunks = chunk_sections("u", page.title, page.sections, max_words=60, overlap_words=10)
    assert all(len(c.text.split()) <= 90 for c in chunks)
    rows = [line for c in chunks for line in c.text.split("\n") if line.startswith("Tenure:")]
    assert len(rows) == 5  # every table row survives intact


def test_conflict_detection_between_pages():
    facts = extract_facts("a", "Fixed Deposit", "Tenure: 1 year | Interest rate (General): 7.25%")
    facts += extract_facts("b", "FAQ", "The interest rate for a 1 year FD for general customers is 7.10%.")
    conflicts = find_conflicts(facts)
    assert len(conflicts) == 1
    assert {v["value"] for v in conflicts[0]["values"]} == {"7.25%", "7.10%"}


def test_crawl_end_to_end(pipeline, db, store):
    run_id = asyncio.run(pipeline.crawl())
    run = db.one("SELECT * FROM crawl_runs WHERE id=?", (run_id,))
    pages = {r["url"] for r in db.all("SELECT url FROM pages WHERE status='ok'")}
    errors = {(r["url"].rsplit("/", 1)[-1], r["kind"]) for r in db.all("SELECT url, kind FROM crawl_errors")}

    assert pages == {f"{HOST}/savings", f"{HOST}/fd", f"{HOST}/charges"}
    assert run["duplicates"] == 2          # /copy-of-savings (same content) and /old-fd (redirect to /fd)
    assert run["blocked"] == 1             # bot challenge recorded, not bypassed
    assert ("blocked", "blocked") in errors
    assert ("gone", "not_found") in errors
    assert ("secret", "disallowed") in errors  # robots.txt respected
    assert ("login", "excluded") in errors      # exclusion rule
    assert run["status"] == "partial" and run["index_version"]
    # /old-fd redirects to /fd and is recorded as an alias
    assert db.one("SELECT url FROM url_aliases WHERE alias=?", (f"{HOST}/old-fd",))["url"] == f"{HOST}/fd"
    # FD rate stated differently on two pages -> conflict flagged
    assert db.one("SELECT COUNT(*) n FROM conflicts")["n"] == 1
    assert store.live().search("savings account minimum balance")[0].chunk.url == f"{HOST}/savings"


def test_recrawl_unchanged_then_rollback(pipeline, db, store):
    asyncio.run(pipeline.crawl())
    r2 = asyncio.run(pipeline.crawl())
    run = db.one("SELECT * FROM crawl_runs WHERE id=?", (r2,))
    assert run["changed"] == 0 and run["unchanged"] == 3 and run["duplicates"] == 2
    v_live = db.live_version()
    v_prev = store.rollback()
    assert v_prev < v_live and db.live_version() == v_prev


def test_failed_build_keeps_live_index(pipeline, db, store, monkeypatch):
    asyncio.run(pipeline.crawl())
    live = db.live_version()
    db.execute("UPDATE pages SET status='removed' WHERE url != ?", (f"{HOST}/charges",))
    vid, msg = pipeline.build_version()
    assert vid is None and "unchanged" in msg
    assert db.live_version() == live


def test_import_demo_corpus(demo_store, db):
    run = db.one("SELECT * FROM crawl_runs ORDER BY id DESC LIMIT 1")
    n_files = len(list(DEMO.glob("*.html")))
    assert run["status"] == "ok" and run["fetched"] == n_files
    assert db.one("SELECT COUNT(*) n FROM conflicts")["n"] >= 1


def test_priority_order_puts_rates_and_charges_first():
    from saathi.config import Settings
    from saathi.ingest.pipeline import prioritize

    targets = {
        "https://x.test/about-us": "2026-12-01",
        "https://x.test/savings-account": "2026-01-01",
        "https://x.test/schedule-of-charges": None,
        "https://x.test/interest-rates": "2026-05-01",
        "https://x.test/fixed-deposit": "2026-11-01",
        "https://x.test/kyc-documents": None,
    }
    order = [u.rsplit("/", 1)[-1] for u, _ in prioritize(targets, Settings(_env_file=None).priority_patterns)]
    assert order == ["interest-rates", "schedule-of-charges", "kyc-documents",
                     "fixed-deposit", "savings-account",  # same group: newer lastmod first
                     "about-us"]


def test_crawl_records_progress(pipeline, db):
    run_id = asyncio.run(pipeline.crawl())
    run = db.one("SELECT * FROM crawl_runs WHERE id=?", (run_id,))
    assert run["phase"] == "done"
    assert run["processed"] == run["discovered"] > 0  # every discovered URL was accounted for
    assert run["updated_at"] >= run["started_at"]


def test_crawl_with_thread_extraction_gives_same_result(settings, db, store):
    settings.extract_workers = 1  # no process pool
    from saathi.ingest.pipeline import CrawlPipeline

    p = CrawlPipeline(settings, db, store, transport=httpx.MockTransport(site_handler))
    run = db.one("SELECT * FROM crawl_runs WHERE id=?", (asyncio.run(p.crawl()),))
    pages = {r["url"] for r in db.all("SELECT url FROM pages WHERE status='ok'")}
    assert pages == {f"{HOST}/savings", f"{HOST}/fd", f"{HOST}/charges"}
    assert run["duplicates"] == 2


def test_import_reads_browser_batch_files(settings, db, tmp_path):
    import json as _json

    from saathi.index.embeddings import LocalEmbedder
    from saathi.index.store import IndexStore
    from saathi.ingest.pipeline import CrawlPipeline

    page = ('<html><head><title>FD Rates</title><link rel="canonical" href="https://www.au.bank.in/fd-rates"></head>'
            '<body><main><h1>Fixed deposit rates</h1><p>One year deposits earn 7.25% per annum\u2028for general customers.</p>'
            '</main></body></html>')
    nocanon = page.replace('<link rel="canonical" href="https://www.au.bank.in/fd-rates">', "").replace("Fixed deposit", "Recurring deposit")
    # ensure_ascii=False keeps U+2028 raw, as the browser's JSON.stringify does
    lines = [_json.dumps({"path": "/fd-rates", "title": "FD", "html": page}, ensure_ascii=False),
             _json.dumps({"path": "/rd-rates", "title": "RD", "html": nocanon}, ensure_ascii=False), "not json"]
    (tmp_path / "au_pages_part1.jsonl").write_text("\n".join(lines))
    pipe = CrawlPipeline(settings, db, IndexStore(db, LocalEmbedder()))
    run = db.one("SELECT * FROM crawl_runs WHERE id=?", (pipe.import_dir(tmp_path),))
    assert run["status"] == "ok" and run["changed"] == 2
    urls = {r["url"] for r in db.all("SELECT url FROM pages")}
    assert urls == {"https://www.au.bank.in/fd-rates", "https://www.au.bank.in/rd-rates"}


def _tiny_pdf(text: str) -> bytes:
    """A minimal one-page PDF with a line of text (no extra libraries needed)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % x for x in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)


def test_import_reads_pdfs_from_batch_files_with_their_real_links(tmp_path, pipeline, db):
    import base64
    import json as _json
    recs = [{"url": "https://bank.example/pdf/charges.pdf", "title": "Credit Card Schedule of Charges",
             "pdf_b64": base64.b64encode(_tiny_pdf("Late payment fee is Rs 950 per month")).decode()},
            {"url": "https://bank.example/pdf/missing.pdf", "title": "Missing",
             "pdf_b64": base64.b64encode(b"<html>Not found</html>").decode()}]
    (tmp_path / "au_pdfs_part1.jsonl").write_text("\n".join(_json.dumps(r) for r in recs) + "\n", encoding="utf-8")
    pipeline.import_dir(tmp_path, base_url="https://bank.example")
    row = db.one("SELECT title, text FROM pages WHERE url LIKE '%charges.pdf'")
    assert row and row["title"] == "Credit Card Schedule of Charges" and "950" in row["text"]
    assert not db.one("SELECT 1 FROM pages WHERE url LIKE '%missing.pdf'")      # an error page is not a PDF


def test_pdf_lines_are_rejoined_into_sentences_but_table_rows_stay_apart():
    from saathi.ingest.extract import _unwrap
    out = _unwrap(["Late payment charges of", "15% will be levied on the due date of May 5,", "2024.",
                   "PRA Opening (One Time) Rs.15/- Rs.15/-", "PRA Maintenance (Per Annum) Rs.20/-"])
    assert out == ["Late payment charges of 15% will be levied on the due date of May 5, 2024.",
                   "PRA Opening (One Time) Rs.15/- Rs.15/-", "PRA Maintenance (Per Annum) Rs.20/-"]


def test_a_converted_pdf_replaces_the_raw_one_and_its_tables_become_rows(tmp_path, pipeline, db):
    import base64
    import json as _json
    url = "https://bank.example/pdf/charges.pdf"
    md = ("## Schedule of charges\n\n| Fee | Amount | Amount |\n|---|---|---|\n"
          "| Late Payment Charges | 15% of Total Amount Due | 15% of Total Amount Due |\n\n<!-- image -->\n"
          "Charges are revised from time to time.\n")
    (tmp_path / "raw.jsonl").write_text(_json.dumps({"url": url, "title": "Charges",
        "pdf_b64": base64.b64encode(_tiny_pdf("Old garbled text")).decode()}) + "\n", encoding="utf-8")
    (tmp_path / "converted.jsonl").write_text(_json.dumps({"url": url, "title": "Charges", "markdown": md}) + "\n",
                                              encoding="utf-8")
    pipeline.import_dir(tmp_path, base_url="https://bank.example")
    text = db.one("SELECT text FROM pages WHERE url=?", (url,))["text"]
    assert "Fee: Late Payment Charges | Amount: 15% of Total Amount Due" in text
    assert "garbled" not in text and "image" not in text
