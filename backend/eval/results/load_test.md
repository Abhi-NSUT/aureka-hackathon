# Load test (local laptop, 2026-12-04)

Command: `uv run python eval/load_test.py --url http://127.0.0.1:8765 --users N --requests R`
Setup: offline mode, demo corpus, streaming `/v1/chat`, each simulated user holding a session with
50-300 ms think time. **The load generator and the server ran on the same Apple-silicon laptop**, so
they competed for CPU; treat these as a floor, not as production capacity.

| Users | Requests | Server | Throughput | p50 | p95 | Errors |
|---|---|---|---|---|---|---|
| 50  | 200 | 1 process   | 83 req/s | 0.20 s | 0.40 s | 0 |
| 200 | 600 | 1 process   | 70 req/s | 1.30 s | 5.64 s | 0 |
| 200 | 600 | 4 processes | 86 req/s | 0.70 s | 4.78 s | 0 |

**Shared state across processes (2026-12-12).** Conversation memory and the rate limit now live in the
shared SQLite file, so every process sees the same conversation and the same limit (the load test raises the
limit, because all simulated users come from one IP). Same machine, 4 processes, 200 users, 600 requests,
two runs each:

| State kept in | Throughput | p50 | p95 | Errors |
|---|---|---|---|---|
| each process (old) | 70-77 req/s | 1.1-1.4 s | 5.0-5.7 s | 0 |
| shared SQLite (new) | 66-69 req/s | 1.3-1.4 s | 5.3-5.5 s | 0 |

About 5-10% less throughput for correct follow-ups and a real per-client limit; no database lock errors.

What this shows: no failed or dropped requests at 200 concurrent users; latency grows by queueing once a
single machine saturates. In production the answer path is stateless (sessions move to DynamoDB /
ElastiCache), so capacity scales out horizontally behind a load balancer, and the semantic cache absorbs
repeated questions. With a paid LLM enabled, model latency (typically seconds) dominates and should be
re-measured in the sandbox.
