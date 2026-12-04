"""Concurrent-user load test against a running server (local by default; never point it at a
site you don't own).

  uv run python eval/load_test.py --url http://127.0.0.1:8000 --users 50 --requests 4

Each simulated user holds a session and sends a short conversation of benchmark questions.
Reports throughput, latency percentiles (time to full streamed answer), and error / 429 counts.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import time
from pathlib import Path

import httpx

QUESTIONS = [json.loads(line)["turns"][-1]
             for line in (Path(__file__).parent / "benchmark_demo.jsonl").read_text(encoding="utf-8").splitlines()
             if line.strip()]


async def user(client: httpx.AsyncClient, url: str, key: str, n: int, lat: list, codes: dict, uid: int) -> None:
    sid = f"load-{uid}"
    rnd = random.Random(uid)
    for _ in range(n):
        q = rnd.choice(QUESTIONS)
        t0 = time.perf_counter()
        try:
            async with client.stream("POST", f"{url}/v1/chat", headers={"X-Saathi-Key": key},
                                     json={"message": q, "session_id": sid, "stream": True}) as r:
                async for _ in r.aiter_bytes():
                    pass
                codes[r.status_code] = codes.get(r.status_code, 0) + 1
                if r.status_code == 200:
                    lat.append((time.perf_counter() - t0) * 1000)
        except httpx.HTTPError as e:
            codes[type(e).__name__] = codes.get(type(e).__name__, 0) + 1
        await asyncio.sleep(rnd.uniform(0.05, 0.3))  # think time


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--key", default="pk_demo_123")
    ap.add_argument("--users", type=int, default=50)
    ap.add_argument("--requests", type=int, default=4, help="questions per user")
    a = ap.parse_args()
    lat: list[float] = []
    codes: dict = {}
    limits = httpx.Limits(max_connections=a.users, max_keepalive_connections=a.users)
    async with httpx.AsyncClient(timeout=60, limits=limits) as client:
        t0 = time.perf_counter()
        await asyncio.gather(*(user(client, a.url, a.key, a.requests, lat, codes, i) for i in range(a.users)))
        wall = time.perf_counter() - t0
    lat.sort()
    total = sum(v for v in codes.values())
    report = {
        "users": a.users, "requests": total, "wall_s": round(wall, 2),
        "throughput_rps": round(total / wall, 1),
        "ok": codes.get(200, 0), "rate_limited_429": codes.get(429, 0),
        "errors": {k: v for k, v in codes.items() if k not in (200, 429)},
        "latency_ms": {"p50": round(statistics.median(lat), 1) if lat else None,
                       "p95": round(lat[int(0.95 * (len(lat) - 1))], 1) if lat else None,
                       "max": round(lat[-1], 1) if lat else None},
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
