"""The stateless model service: four roles behind POST /v1/score (ADR 0001, doc/04, doc/08 s5).

Each role is one module with one entry point `score_all(request, params, prior)`. Each runs in
its own guard with a time budget; a role that raises, runs over budget or is disabled returns
`unavailable` and the others still run (RES-05). No database, no network, no wall clock.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import FastAPI

from nrw.common import logs, metrics
from nrw.common.config import get_settings
from nrw.common.http import install
from nrw.common.logs import log_event
from nrw.common.policy import load_policy
from nrw.contracts.role_io import ROLE_NAMES, DmaRoles, RoleOutput, ScoreRequest, ScoreResponse
from nrw.intelligence.roles import citizen, hydraulic, impact, temporal

ROLE_MODULES = {"temporal": temporal, "hydraulic": hydraulic, "citizen": citizen, "impact": impact}


def run_roles(request: ScoreRequest, disabled: frozenset[str], policy: dict[str, Any]) -> ScoreResponse:
    role_params = policy["roles"]
    budget = float(role_params["time_budget_s"])
    outputs: dict[str, dict[str, RoleOutput]] = {}
    role_status: dict[str, str] = {}
    unresolved: list = []
    for name in ROLE_NAMES:  # fixed order: Impact reads Temporal's band
        if name in disabled:
            role_status[name] = "disabled"
            log_event(f"intelligence.{name}", "role.unavailable", logging.WARNING, role=name, reason="disabled")
            continue
        start = time.perf_counter()
        try:
            result, extra = ROLE_MODULES[name].score_all(request, role_params, outputs)
            elapsed = time.perf_counter() - start
            metrics.ROLE_SECONDS.labels(name).observe(elapsed)
            if elapsed > budget:
                role_status[name] = "over_budget"
                log_event(f"intelligence.{name}", "role.unavailable", logging.WARNING, role=name,
                          reason="over_budget", seconds=round(elapsed, 3))
                continue
            outputs[name] = result
            role_status[name] = "ok"
            if name == "citizen":
                unresolved = extra.get("unresolved_reports", [])
            log_event(f"intelligence.{name}", "role.scored", role=name, dmas=len(result),
                      seconds=round(elapsed, 4))
        except Exception as exc:  # the guard: one failing role never stops the others
            role_status[name] = "error"
            log_event(f"intelligence.{name}", "role.unavailable", logging.WARNING, role=name,
                      reason="error", error=type(exc).__name__)
    for name in ROLE_NAMES:
        metrics.ROLE_STATUS.labels(name).set(1 if role_status.get(name) == "ok" else 0)

    dmas = []
    for bundle in request.dmas:
        roles = {}
        for name in ROLE_NAMES:
            out = outputs.get(name, {}).get(bundle.dma_id)
            roles[name] = out if out is not None else RoleOutput(status="unavailable")
        dmas.append(DmaRoles(dma_id=bundle.dma_id, roles=roles))
    return ScoreResponse(model_version=policy["model_version"], dmas=dmas,
                         unresolved_reports=unresolved, role_status=role_status)


def role_health(disabled: frozenset[str]) -> dict[str, str]:
    return {name: ("unavailable" if name in disabled else "ok") for name in ROLE_NAMES}


def create_app() -> FastAPI:
    settings = get_settings()
    logs.configure("intelligence", settings.log_level)
    policy = load_policy()
    app = FastAPI(title="NRW intelligence service", version=policy["model_version"])
    install(app, "intelligence")

    @app.get("/health")
    def health():
        roles = role_health(settings.disabled_roles)
        available = [r for r, s in roles.items() if s == "ok"]
        status = "ok" if len(available) == len(roles) else ("degraded" if available else "down")
        reasons = [f"role_disabled:{r}" for r, s in roles.items() if s != "ok"]
        return {"status": status, "reasons": reasons, "roles": roles, "model_version": policy["model_version"]}

    @app.get("/v1/version")
    def version():
        return {"model_version": policy["model_version"], "policy_version": policy["policy_version"]}

    @app.post("/v1/score", response_model=ScoreResponse)
    def score(request: ScoreRequest):
        return run_roles(request, settings.disabled_roles, policy)

    log_event("intelligence", "service.started", model_version=policy["model_version"],
              disabled_roles=sorted(settings.disabled_roles))
    return app


app = create_app()
