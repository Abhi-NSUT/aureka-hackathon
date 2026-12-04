"""Sitemap discovery and URL policy (allow-list, exclusions, normalisation)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

from bs4 import BeautifulSoup

TRACKING_PARAMS = re.compile(r"^(utm_|gclid|fbclid|msclkid|_ga|ref$|source$)")


@dataclass(frozen=True)
class SitemapEntry:
    url: str
    lastmod: str | None = None


def normalize_url(url: str) -> str:
    """Canonical form used as the page key: https, lowercase host, no fragment,
    no tracking params, no trailing slash (except root), sorted query."""
    parts = urlsplit(url.strip())
    scheme = "https" if parts.scheme in ("http", "https", "") else parts.scheme
    host = parts.netloc.lower()
    if host.endswith(":443"):
        host = host[:-4]
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query) if not TRACKING_PARAMS.match(k)))
    return urlunsplit((scheme, host, path, query, ""))


class UrlPolicy:
    def __init__(self, allowed_hosts: list[str], exclude_patterns: list[str]):
        self.allowed_hosts = {h.lower() for h in allowed_hosts}
        self.excludes = [re.compile(p, re.I) for p in exclude_patterns]

    def allowed(self, url: str) -> tuple[bool, str]:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            return False, "scheme"
        if parts.netloc.lower() not in self.allowed_hosts:
            return False, "host not on allow-list"
        for rx in self.excludes:
            if rx.search(url):
                return False, f"excluded by rule {rx.pattern}"
        return True, ""


def parse_sitemap(xml: str) -> tuple[list[SitemapEntry], list[str]]:
    """Return (page entries, child sitemap URLs) from a sitemap or sitemap index document."""
    soup = BeautifulSoup(xml, "xml")
    children = [loc.get_text(strip=True) for sm in soup.find_all("sitemap") if (loc := sm.find("loc"))]
    pages: list[SitemapEntry] = []
    for u in soup.find_all("url"):
        loc = u.find("loc")
        if not loc:
            continue
        lm = u.find("lastmod")
        pages.append(SitemapEntry(loc.get_text(strip=True), lm.get_text(strip=True) if lm else None))
    return pages, children
