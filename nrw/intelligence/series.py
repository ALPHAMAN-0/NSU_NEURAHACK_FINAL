"""Small numeric helpers shared by the roles. Pure functions; no wall clock."""
from __future__ import annotations

import math
from datetime import datetime
from statistics import median

from nrw.common.clock import parse_ts


def ts(value: str) -> datetime:
    return parse_ts(value)


def pct_change(new: float | None, old: float | None) -> float | None:
    if new is None or old is None or old == 0:
        return None
    return (new - old) / old * 100.0


def safe_median(values: list[float]) -> float | None:
    values = [v for v in values if v is not None]
    return median(values) if values else None


def apparent_loss(row) -> float | None:
    if row.inflow_kl is None or row.metered_consumption_kl is None:
        return None
    return row.inflow_kl - row.metered_consumption_kl


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def demand_surge(cur, prev, params: dict) -> dict | None:
    """Metered and inflow both up >= 5 % day over day while night flow changes <= 3 % (RDM-08)."""
    if cur is None or prev is None:
        return None
    m = pct_change(cur.metered_consumption_kl, prev.metered_consumption_kl)
    i = pct_change(cur.inflow_kl, prev.inflow_kl)
    n = pct_change(cur.night_flow_kl_h, prev.night_flow_kl_h)
    if m is None or i is None or n is None:
        return None
    if m >= params["surge_min_pct"] and i >= params["surge_min_pct"] and abs(n) <= params["surge_night_max_pct"]:
        return {"metered_change_pct": round(m, 1), "inflow_change_pct": round(i, 1),
                "night_flow_change_pct": round(n, 1), "row_ts": cur.ts, "previous_ts": prev.ts}
    return None
