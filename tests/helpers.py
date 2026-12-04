"""Test helpers: an in-memory store with the baseline, scenario files ingested directly, and a
direct call of the four roles (no HTTP)."""
from __future__ import annotations

from pathlib import Path

from nrw.common.policy import load_policy
from nrw.fusion.inputs import build_request
from nrw.ingest import baseline, pipeline, queries
from nrw.ingest.store import Store, current_epoch

ROOT = Path(__file__).resolve().parents[1]
DP = ROOT / "Data_Pack"
SCEN = DP / "scenarios"


def baseline_store() -> Store:
    s = Store(":memory:")
    baseline.load_baseline(s, "startup")
    return s


def ingest_file(store: Store, entity: str, path: Path, origin: str = "upload"):
    with store.write() as conn:
        return pipeline.ingest_bytes(conn, entity, path.read_bytes(), path.name, row_origin=origin,
                                     epoch=current_epoch(conn), source="test", max_bytes=2 * 1024 * 1024)


def score(store: Store, eval_times: dict[str, str] | None = None, disabled=frozenset(), as_of: str | None = None):
    from nrw.intelligence.app import run_roles
    with store.read() as conn:
        clock = as_of or queries.data_clock(conn)
        request = build_request(conn, clock, eval_times or {})
    return run_roles(request, frozenset(disabled), load_policy())


def role(resp, dma_id: str, name: str):
    return next(d for d in resp.dmas if d.dma_id == dma_id).roles[name]


def patterns(output) -> list[str]:
    return [p.type for p in output.patterns]
