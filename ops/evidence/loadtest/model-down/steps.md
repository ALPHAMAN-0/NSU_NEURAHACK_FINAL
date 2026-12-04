# Load test: GET /api/v1/queue

Produced by `ops/loadtest/locustfile.py` (Locust, headless). Raw numbers in `steps.json`; Locust's cumulative report in `queue_stats.csv` and `queue.html`.

| Step | Users | Duration | Requests | Requests per second | p50 | p95 | p99 | Max | Error count | Error rate |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 10 | 60 s | 595 | 9.92 | 8.6 ms | 12.4 ms | 19.1 ms | 31.7 ms | 0 | 0.00 % |
| 2 | 25 | 60 s | 1487 | 24.78 | 7.5 ms | 14.1 ms | 29.4 ms | 47.2 ms | 0 | 0.00 % |
| 3 | 50 | 60 s | 2982 | 49.7 | 5.5 ms | 12.7 ms | 26.3 ms | 56.8 ms | 0 | 0.00 % |

| Run context | Value |
|---|---|
| Target | http://api:8000 GET /api/v1/queue |
| Commit | 1df8b97 |
| Started (UTC) | 2026-12-04T08:48:24Z |
| Locust | 2.32.5 |
| Steps | 10, 25, 50 users, 60 s each |
| Spawn rate | 50 users/s |
| User wait time | 0.5-1.5 s between requests |
| Host specification (supplied) | Apple M2, 8 cores 16 GiB 29.9.2, 8 CPUs, 8215052288 bytes for containers; |
| Load generator platform | Linux-7.0.14-linuxkit-aarch64-with-glibc2.41 |
| CPU architecture | aarch64 |
| CPUs visible to the container | 8 |
| Memory visible to the container | 7.7 GiB |

A request counts toward the step in which it completed. Each step includes the seconds in which Locust adds the new users (spawn rate in the run context). Locust counts a request as failed when the response has an error status or the connection fails.
