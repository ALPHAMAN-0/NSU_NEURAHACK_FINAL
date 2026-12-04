"""The operator API and UI process (skeleton; filled in from milestone M2 on)."""
from __future__ import annotations

from fastapi import FastAPI

from nrw.common import logs
from nrw.common.config import get_settings
from nrw.common.http import install
from nrw.common.logs import log_event
from nrw.common.policy import versions


def create_app() -> FastAPI:
    settings = get_settings()
    logs.configure("api", settings.log_level)
    app = FastAPI(title="NRW command platform API", version=versions()["api_version"])
    install(app, "api")

    @app.get("/health")
    def health():
        return {"status": "starting", "reasons": [], "components": {}}

    @app.get("/api/v1/version")
    def version():
        return versions()

    log_event("api", "service.started", **versions())
    return app


app = create_app()
