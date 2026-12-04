# Load Test Evidence — NRW & Leak Prioritization Command Platform

* **Command:** `python loadtest.py --self-host --n 2000 --concurrency 30`
* **Target:** `GET /queue?limit=20` (materialized SQLite WAL queue) + `GET /health`
* **Note:** Cold first request (`5.61 ms`) and 50-request warm-up (`90.69 ms` total) measured separately prior to the `2000`-request warm burst.

| Endpoint | Requests | Concurrency | Throughput (req/s) | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Error Rate | Status Codes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `/queue?limit=20` | 2000 | 30 | 403.8 | 72.11 | 53.25 | 190.45 | 281.41 | 671.14 | 0.0000% | `{"200": 2000}` |
| `/health` | 300 | 15 | 626.2 | 23.33 | 21.68 | 39.24 | 48.13 | 59.56 | 0.0000% | `{"200": 300}` |

![Load Test Latency Distribution](assets/loadtest_latency.png)
