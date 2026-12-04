"""`nrwctl`: a thin client over the operator API (doc/08 section 6, SCN-01).

Runs inside the `api` container, so all ingest logic, logs and metrics stay in one place:

    docker compose exec api nrwctl reset-baseline
    docker compose exec api nrwctl replay b
    docker compose exec api nrwctl ingest dma_metrics /data_pack/samples/invalid_ingest.csv
    docker compose exec api nrwctl refresh
    docker compose exec api nrwctl export-audit > audit.csv
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

ENTITIES = ("dma_master", "dma_metrics", "citizen_reports", "work_orders", "pressure_events", "critical_sites",
            "crews", "landmark_gazetteer", "pressure_feed_status", "work_order_update", "dma_boundaries")
SCENARIOS = ("a", "b", "c", "d", "e", "c-restore")


def _base_url() -> str:
    return os.environ.get("NRW_API_URL", f"http://127.0.0.1:{os.environ.get('API_PORT_INTERNAL', '8000')}")


def _print(resp: httpx.Response) -> int:
    try:
        body = resp.json()
        print(json.dumps(body, indent=2, ensure_ascii=False))
    except ValueError:
        print(resp.text)
    return 0 if resp.status_code < 400 else 1


def summarise_batches(body: dict) -> None:
    for b in body.get("batches", []):
        print(f"  {b['entity']:<22} {b['file']:<34} {b['status']:<9} accepted={b['accepted']} "
              f"rejected={b['rejected']} unchanged={b['unchanged']}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nrwctl", description="NRW command platform CLI (calls the operator API)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("reset-baseline", help="new epoch, baseline reloaded")
    p = sub.add_parser("replay", help="replay one scenario bundle")
    p.add_argument("scenario", choices=SCENARIOS)
    p = sub.add_parser("ingest", help="ingest one file for one entity")
    p.add_argument("entity", choices=ENTITIES)
    p.add_argument("file", type=Path)
    sub.add_parser("refresh", help="recompute the ranking now")
    p = sub.add_parser("export-audit", help="CSV export of audit events to stdout")
    p.add_argument("--epoch", default="all", help="all, current or an epoch number")
    p.add_argument("--case-id", default=None)
    args = parser.parse_args(argv)
    base = _base_url()
    timeout = httpx.Timeout(120.0, connect=5.0)

    with httpx.Client(base_url=base, timeout=timeout) as client:
        if args.cmd == "reset-baseline":
            resp = client.post("/api/v1/baseline/reset")
            if resp.status_code < 400:
                body = resp.json()
                summarise_batches(body)
                print(json.dumps({"epoch": body["epoch"], "snapshot_id": body.get("snapshot_id")}))
                return 0
            return _print(resp)
        if args.cmd == "replay":
            resp = client.post(f"/api/v1/scenarios/{args.scenario}/replay")
            if resp.status_code < 400:
                body = resp.json()
                summarise_batches(body)
                print(json.dumps({k: body.get(k) for k in ("scenario_id", "applied", "changed", "snapshot_id")}))
                return 0
            return _print(resp)
        if args.cmd == "ingest":
            path = args.file.resolve()
            if not path.is_file():
                print(f"nrwctl: no such file: {args.file}", file=sys.stderr)
                return 2
            with open(path, "rb") as fh:
                resp = client.post(f"/api/v1/ingest/{args.entity}", files={"file": (path.name, fh)},
                                   data={"source_path": str(path)})
            return _print(resp)
        if args.cmd == "refresh":
            return _print(client.post("/api/v1/ranking/refresh"))
        if args.cmd == "export-audit":
            params = {"epoch": args.epoch}
            if args.case_id:
                params["case_id"] = args.case_id
            resp = client.get("/api/v1/audit/export", params=params)
            if resp.status_code >= 400:
                return _print(resp)
            sys.stdout.write(resp.text)
            return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
