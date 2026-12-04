from pathlib import Path

import httpx
import pytest

from saathi.config import Settings
from saathi.db import DB
from saathi.index.embeddings import LocalEmbedder
from saathi.index.store import IndexStore
from saathi.ingest.pipeline import CrawlPipeline

DEMO = Path(__file__).resolve().parent.parent / "demo_corpus"
HOST = "https://www.bank.test"


def page(title: str, body: str, canonical: str | None = None) -> str:
    canon = f'<link rel="canonical" href="{canonical}">' if canonical else ""
    return (f"<html><head><title>{title}</title>{canon}</head><body><nav>Menu Home Loans</nav>"
            f"<main><h1>{title}</h1>{body}</main><footer>Copyright</footer></body></html>")


SAVINGS_BODY = (
    "<p>Open a savings account with PAN and Aadhaar. The minimum balance for the savings account is ₹10,000 in metro branches.</p>"
    "<h2>Interest</h2><p>Savings account interest rate is 3.50% per annum on balances up to ₹1 lakh.</p>"
)

SITE = {
    "/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /private/\n"),
    "/sitemap-index.xml": (200, "application/xml",
                           f"<sitemapindex><sitemap><loc>{HOST}/sitemap-1.xml</loc></sitemap></sitemapindex>"),
    "/sitemap-1.xml": (200, "application/xml", "<urlset>" + "".join(
        f"<url><loc>{HOST}{p}</loc><lastmod>2026-11-01</lastmod></url>"
        for p in ["/savings", "/fd?utm_source=x", "/old-fd", "/copy-of-savings", "/gone", "/blocked",
                  "/private/secret", "/login", "/charges"]) + "</urlset>"),
    "/savings": (200, "text/html", page("Savings Account", SAVINGS_BODY)),
    "/copy-of-savings": (200, "text/html", page("Savings Account", SAVINGS_BODY)),
    "/fd": (200, "text/html", page("Fixed Deposit",
        "<table><tr><th>Tenure</th><th>Interest rate (General)</th></tr><tr><td>1 year</td><td>7.25%</td></tr></table>")),
    "/charges": (200, "text/html", page("Schedule of Charges",
        "<p>Fixed deposit interest rate for 1 year general customers is 7.00% as per the old circular.</p>"
        "<p>SMS alerts cost ₹15 per quarter.</p>")),
    "/gone": (404, "text/html", "not found"),
    "/blocked": (403, "text/html", "<html><title>Just a moment...</title>challenges.cloudflare.com</html>"),
    "/private/secret": (200, "text/html", page("Secret", "<p>should never be fetched</p>")),
}


def site_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/old-fd":
        return httpx.Response(301, headers={"location": f"{HOST}/fd"})
    status, ctype, body = SITE.get(path, (404, "text/plain", "nope"))
    return httpx.Response(status, headers={"content-type": ctype}, text=body)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path,
        sitemap_urls=[f"{HOST}/sitemap-index.xml"],
        allowed_hosts=["www.bank.test"],
        crawl_delay_s=0,
        refresh_hour_ist=-1,
    )


@pytest.fixture
def db(settings) -> DB:
    return DB(settings.db_path)


@pytest.fixture
def store(db) -> IndexStore:
    return IndexStore(db, LocalEmbedder())


@pytest.fixture
def pipeline(settings, db, store) -> CrawlPipeline:
    return CrawlPipeline(settings, db, store, transport=httpx.MockTransport(site_handler))


@pytest.fixture
def demo_store(settings, db, store) -> IndexStore:
    CrawlPipeline(settings, db, store).import_dir(DEMO)
    return store
