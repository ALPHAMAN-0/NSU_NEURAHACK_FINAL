# Load Test Evidence — NRW & Leak Prioritization Command Platform

* **Command:** `python loadtest.py --self-host --n 2000 --concurrency 30`
* **Target:** `GET /queue?limit=20` (materialized SQLite WAL queue) + `GET /health`
* **Note:** Includes 20-request warm-up (`116.88 ms` total) prior to the measured `2000`-request burst.

| Endpoint | Requests | Concurrency | Throughput (req/s) | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Error Rate | Status Codes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `/queue?limit=20` | 2000 | 30 | 421.7 | 65.73 | 8.47 | 137.74 | 1745.29 | 3774.79 | 0.0000% | `{"200": 2000}` |
| `/health` | 300 | 15 | 410.5 | 28.42 | 6.39 | 142.59 | 372.26 | 682.51 | 0.0000% | `{"200": 300}` |

![Load Test Latency Distribution](assets/loadtest_latency.png)
