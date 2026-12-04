"""Polite HTTP fetching: robots.txt, rate limiting, conditional requests, redirect and
bot-challenge detection. A bot challenge is reported as 'blocked', never bypassed."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx


@dataclass
class FetchResult:
    url: str                       # requested URL
    final_url: str = ""            # after redirects
    status: int = 0
    kind: str = "ok"               # ok | not_modified | blocked | not_found | error | disallowed
    content_type: str = ""
    body: bytes = b""
    etag: str | None = None
    last_modified: str | None = None
    redirects: list[str] = field(default_factory=list)
    detail: str = ""


def looks_like_bot_challenge(resp: httpx.Response) -> bool:
    if resp.headers.get("cf-mitigated") == "challenge":
        return True
    if resp.status_code in (403, 429, 503):
        head = resp.content[:4000].lower()
        return b"just a moment" in head or b"challenges.cloudflare.com" in head or b"captcha" in head
    return False


class Fetcher:
    def __init__(self, user_agent: str, concurrency: int = 2, delay_s: float = 1.0, timeout_s: float = 20.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.user_agent = user_agent
        self.delay_s = delay_s
        self._sem = asyncio.Semaphore(concurrency)
        self._robots: dict[str, RobotFileParser | None] = {}
        self._last_hit: dict[str, float] = {}
        self._host_lock: dict[str, asyncio.Lock] = {}
        self.client = httpx.AsyncClient(
            headers={"User-Agent": user_agent, "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8"},
            follow_redirects=True, timeout=timeout_s, transport=transport,
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def _robots_for(self, url: str) -> RobotFileParser | None:
        p = urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp = RobotFileParser()
            try:
                r = await self.client.get(base + "/robots.txt")
                if r.status_code == 200 and not looks_like_bot_challenge(r):
                    rp.parse(r.text.splitlines())
                else:
                    rp = None  # unknown robots: allow, but stay polite
            except httpx.HTTPError:
                rp = None
            self._robots[base] = rp
        return self._robots[base]

    async def allowed_by_robots(self, url: str) -> bool:
        rp = await self._robots_for(url)
        return True if rp is None else rp.can_fetch(self.user_agent, url)

    async def _throttle(self, host: str) -> None:
        lock = self._host_lock.setdefault(host, asyncio.Lock())
        async with lock:
            wait = self._last_hit.get(host, 0) + self.delay_s - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_hit[host] = time.monotonic()

    async def fetch(self, url: str, etag: str | None = None, last_modified: str | None = None,
                    retries: int = 2) -> FetchResult:
        if not await self.allowed_by_robots(url):
            return FetchResult(url=url, kind="disallowed", detail="robots.txt disallows this URL")
        headers = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        host = urlsplit(url).netloc
        attempt = 0
        while True:
            async with self._sem:
                await self._throttle(host)
                try:
                    resp = await self.client.get(url, headers=headers)
                except httpx.HTTPError as e:
                    if attempt < retries:
                        attempt += 1
                        await asyncio.sleep(2 ** attempt)
                        continue
                    return FetchResult(url=url, kind="error", detail=f"{type(e).__name__}: {e}")
            res = FetchResult(
                url=url, final_url=str(resp.url), status=resp.status_code,
                content_type=resp.headers.get("content-type", "").split(";")[0].strip().lower(),
                body=resp.content, etag=resp.headers.get("etag"),
                last_modified=resp.headers.get("last-modified"),
                redirects=[str(h.url) for h in resp.history],
            )
            if looks_like_bot_challenge(resp):
                res.kind, res.detail = "blocked", "bot challenge (e.g. Cloudflare); not bypassed"
            elif resp.status_code == 304:
                res.kind = "not_modified"
            elif resp.status_code in (404, 410):
                res.kind = "not_found"
            elif resp.status_code >= 500 and attempt < retries:
                attempt += 1
                await asyncio.sleep(2 ** attempt)
                continue
            elif resp.status_code >= 400:
                res.kind, res.detail = "error", f"HTTP {resp.status_code}"
            return res
