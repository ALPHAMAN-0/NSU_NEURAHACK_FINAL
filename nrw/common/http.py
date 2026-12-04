"""Shared FastAPI pieces: request-id + metrics middleware and the error envelope (doc/08 s1)."""
from __future__ import annotations

import re
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from nrw.common import metrics
from nrw.common.logs import log_event, request_id_var

REQUEST_ID_RE = re.compile(r"[A-Za-z0-9_-]{8,64}")


class ApiError(Exception):
    """An error returned in the envelope {"error": {"code", "message", "details"}}."""

    def __init__(self, status: int, code: str, message: str, details: list[dict] | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or []


def envelope(status: int, code: str, message: str, details: list[dict] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status,
                        content={"error": {"code": code, "message": message, "details": details or []}})


def install(app: FastAPI, component: str) -> None:
    @app.middleware("http")
    async def _observe(request: Request, call_next):
        # A client-supplied id is kept only if it is a plain token: it is written into every log line.
        supplied = request.headers.get("x-request-id") or ""
        rid = supplied if REQUEST_ID_RE.fullmatch(supplied) else uuid.uuid4().hex[:12]
        token = request_id_var.set(rid)
        start = time.perf_counter()
        status = 500
        try:
            response: Response = await call_next(request)
            status = response.status_code
            response.headers["x-request-id"] = rid
            return response
        except Exception:
            log_event(component, "http.request", level=40, exc=True, path_template="unhandled")
            return envelope(500, "internal_error", "Internal error")
        finally:
            route = request.scope.get("route")
            template = getattr(route, "path", "unmatched")
            elapsed = time.perf_counter() - start
            metrics.HTTP_REQUESTS.labels(template, request.method, str(status)).inc()
            metrics.HTTP_LATENCY.labels(template, request.method).observe(elapsed)
            request_id_var.reset(token)

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return envelope(exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        # Never echo input values: report the field path and the reason type only.
        details = []
        for err in exc.errors():
            loc = [str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path")]
            details.append({"field": ".".join(loc) or None, "reason": err.get("type", "invalid")})
        return envelope(422, "validation_error", "Request failed validation", details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return envelope(exc.status_code, code, "Not found" if exc.status_code == 404 else "Request refused")

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log_event(component, "http.request", level=40, error=type(exc).__name__)
        return envelope(500, "internal_error", "Internal error")

    @app.get("/metrics", include_in_schema=False)
    def _metrics():
        body, ctype = metrics.render()
        return Response(content=body, media_type=ctype)
