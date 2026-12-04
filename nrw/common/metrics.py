"""Prometheus-format metrics (doc/11 section 6.5). One registry per process."""
from __future__ import annotations

import time

from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest

REGISTRY = CollectorRegistry()

HTTP_REQUESTS = Counter("nrw_http_requests_total", "HTTP requests", ["route", "method", "status"], registry=REGISTRY)
HTTP_LATENCY = Histogram(
    "nrw_http_request_seconds", "HTTP request latency", ["route", "method"], registry=REGISTRY,
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
INGEST_ROWS = Counter("nrw_ingest_rows_total", "Ingested items by result", ["entity", "result"], registry=REGISTRY)
INGEST_REJECTIONS = Counter("nrw_ingest_rejections_total", "Rejected items by reason", ["reason"], registry=REGISTRY)
RECOMPUTES = Counter("nrw_recomputes_total", "Recomputes by ranker and reason", ["ranker", "reason"], registry=REGISTRY)
RECOMPUTE_SECONDS = Histogram("nrw_recompute_seconds", "Recompute duration", registry=REGISTRY)
RECOMPUTE_FAILURES = Counter("nrw_recompute_failures_total", "Recomputes that failed", registry=REGISTRY)
SNAPSHOT_AGE = Gauge("nrw_snapshot_age_seconds", "Age of the served snapshot (wall clock)", registry=REGISTRY)
ROLE_STATUS = Gauge("nrw_role_available", "1 when a role is available", ["role"], registry=REGISTRY)
ROLE_SECONDS = Histogram("nrw_role_seconds", "Role run time per scoring call", ["role"], registry=REGISTRY)
MODEL_SERVICE_UP = Gauge("nrw_model_service_up", "1 when the model-service probe says up", registry=REGISTRY)
FALLBACK_ACTIVE = Gauge("nrw_fallback_active", "1 when the served snapshot uses the fallback ranker", registry=REGISTRY)
DEGRADED_DMAS = Gauge("nrw_degraded_dmas", "DMAs in degraded mode in the served snapshot", registry=REGISTRY)
REVIEW_REQUIRED = Gauge("nrw_review_required_items", "Items with review_required in the served snapshot", registry=REGISTRY)
CASE_TRANSITIONS = Counter("nrw_case_transitions_total", "Case transitions by action", ["action"], registry=REGISTRY)
DATASTORE_READ_ONLY = Gauge("nrw_datastore_read_only", "1 when the datastore is in read-only mode", registry=REGISTRY)
PROBE_CHANGES = Counter("nrw_probe_changes_total", "Model-service probe result changes", registry=REGISTRY)

_snapshot_wall = {"t": None}


def mark_snapshot_served() -> None:
    _snapshot_wall["t"] = time.time()


def render() -> tuple[bytes, str]:
    if _snapshot_wall["t"] is not None:
        SNAPSHOT_AGE.set(time.time() - _snapshot_wall["t"])
    return generate_latest(REGISTRY), CONTENT_TYPE_LATEST
