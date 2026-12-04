"""The `api` process: operator API, operator UI, health and metrics (doc/02, doc/08).

Start-up: open the store, load the baseline on first start, run the start-up recompute, then
start the model-service probe and the read-only trial-write loop. `/health` answers from the
first moment with status `starting`.
"""
from __future__ import annotations

import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI

from nrw.api.routes_api import router as api_router
from nrw.api.state import AppState
from nrw.common import logs
from nrw.common.config import get_settings
from nrw.common.http import install
from nrw.common.logs import log_event
from nrw.common.policy import versions


def create_app(state: AppState | None = None, background: bool = True) -> FastAPI:
    settings = get_settings()
    logs.configure("api", settings.log_level)
    st = state or AppState(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Start-up runs in a thread so /health can answer "starting" while the baseline loads.
        def boot():
            st.startup()
            if background:
                st.start_background()
        t = threading.Thread(target=boot, name="startup", daemon=True)
        t.start()
        app.state.boot_thread = t
        yield
        st.stop()

    app = FastAPI(title="NRW command platform API", version=versions()["api_version"], lifespan=lifespan)
    app.state.nrw = st
    install(app, "api")

    @app.get("/health")
    def health():
        return st.health()

    app.include_router(api_router)
    try:
        from nrw.api.routes_ui import mount_ui
        mount_ui(app)
    except ImportError:  # the UI module is added in its own milestone
        pass
    log_event("api", "service.started", **versions())
    return app


app = create_app()
