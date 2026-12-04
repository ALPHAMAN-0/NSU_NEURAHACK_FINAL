"""JSON-lines logging with one PII filter on the handler (OPS-09, doc/11 section 6).

Every module logs through `log_event`, using the frozen event names. The filter drops
free-text and location fields and masks phone and e-mail patterns in any other string,
so redaction never depends on call sites.
"""
from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
from typing import Any

from nrw.common.clock import fmt_ts, wall_now

EVENTS = frozenset({
    # ingest and replay
    "ingest.batch", "ingest.reject", "ingest.failed", "replay.applied", "replay.failed",
    "baseline.reset", "clock.advanced",
    # roles and fusion
    "role.scored", "role.unavailable", "fusion.run", "fusion.decision", "fusion.error",
    # freeze and fallback
    "freeze.applied", "freeze.released", "fallback.engaged", "fallback.cleared",
    # cases and audit
    "case.transition", "signal.review", "audit.duplicate_suppressed",
    # health and datastore
    "health.change", "datastore.error", "datastore.recovered", "write.refused", "startup.failed",
    # operational extras
    "http.request", "service.started",
})

# Fields that are never logged, whatever their value (free text, places, coordinates).
BLOCKED_KEYS = frozenset({
    "text", "note", "notes", "review_note", "landmark", "aliases", "lat", "lon",
    "centroid_lat", "centroid_lon", "raw", "row", "value", "body", "comment",
})

PHONE_RE = re.compile(r"(?<!\d)(?:\+?88)?0?1[3-9]\d{8}(?!\d)|(?<!\w)\+?\d[\d\s\-]{8,}\d(?!\w)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
_SERVICE = {"name": "nrw"}


def mask(value: str) -> str:
    value = EMAIL_RE.sub("[email]", value)
    return PHONE_RE.sub("[phone]", value)


def redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: ("[redacted]" if k in BLOCKED_KEYS else redact(v)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        return mask(obj)
    return obj


class PiiFilter(logging.Filter):
    """Redacts every structured field and the message before formatting."""

    def filter(self, record: logging.LogRecord) -> bool:
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            record.fields = redact(fields)
        if isinstance(record.msg, str):
            record.msg = mask(record.msg)
        if record.exc_info:
            # Only the exception class is logged, never its text.
            exc_type = record.exc_info[0]
            record.fields = {**(getattr(record, "fields", {}) or {}),
                             "exception": exc_type.__name__ if exc_type else "unknown"}
            record.exc_info = None
            record.exc_text = None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": fmt_ts(wall_now()),
            "level": record.levelname,
            "service": _SERVICE["name"],
            "component": getattr(record, "component", record.name),
            "event": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            for key, value in fields.items():
                if key not in payload:
                    payload[key] = value
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure(service: str, level: str = "INFO", stream=None) -> None:
    _SERVICE["name"] = service
    root = logging.getLogger("nrw")
    root.handlers.clear()
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.addFilter(PiiFilter())
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.propagate = False


def add_handler(handler: logging.Handler) -> None:
    """Attach an extra handler (tests) with the same PII filter and format."""
    handler.addFilter(PiiFilter())
    handler.setFormatter(JsonFormatter())
    logging.getLogger("nrw").addHandler(handler)


def log_event(component: str, event: str, level: int = logging.INFO, exc: bool = False, **fields: Any) -> None:
    logger = logging.getLogger(f"nrw.{component}")
    logger.log(level, event, extra={"component": component, "fields": fields}, exc_info=exc)
