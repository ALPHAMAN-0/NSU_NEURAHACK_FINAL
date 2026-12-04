"""Policy-driven Multi-Role Fusion, Conflict Policy, Scenario C Freshness Gate & Queue Materializer.

Enforces:
- Fixed denominator = sum(ROLE_WEIGHTS.values()) — missing/down roles are NOT renormalized away.
- Coverage penalty: conf *= (n_available / len(ROLES)) ** 0.5
- Billing artifact gate (Scenario A)
- Conflict policy: reports high + SCADA flat -> verification-first + lowered confidence (Scenario B)
- Per-DMA freshness gate (Scenario C): preserves rank snapshots + separate feed_age_min & obs_age_min
- All outputs checked via `safe_language.assert_safe_text`.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from typing import Any

from app.contract import (
    POLICY_VERSION,
    ROLES,
    ROLE_WEIGHTS,
    FactorItem,
    FreshnessInfo,
    QueueItem,
    RoleOut,
)
from app.db import as_of, get_applied_scenarios, get_faults
from app.safe_language import ensure_safe_text
from roles.hydraulic import evaluate_hydraulic
from roles.impact import evaluate_impact, get_crew_capacity_snapshot
from roles.reports import evaluate_reports
from roles.temporal import evaluate_temporal

# Threshold below which review_required=True is forced (NEVER triggers auto-dispatch or auto-case)
_MIN_CONF_FOR_NO_REVIEW = 0.65
_LAST_GOOD_QUEUE: dict[str, Any] | None = None
_LAST_GOOD_TS: float | None = None
_FUSION_METRICS: dict[str, int] = {"conflicts": 0, "role_failures": 0}


_LOG_FUSION = None


def _emit_event(evt: str, **fields: Any) -> None:
    import logging

    global _LOG_FUSION
    if _LOG_FUSION is None:
        _LOG_FUSION = logging.getLogger("nrw_events")
    _LOG_FUSION.info(json.dumps({"evt": evt, **fields}, ensure_ascii=False))


def _build_bangla_alert(
    dma_id: str,
    pattern: str,
    nf_latest: float,
    nf_base: float,
    feed_status: str,
    feed_age_min: float | None,
    rep_unique: int,
) -> str:
    status_bn = {"live": "সচল", "stale": "পুরনো", "offline": "বন্ধ"}.get(feed_status, "অনিশ্চিত")
    ratio = nf_latest / max(0.5, nf_base)
    age_txt = f" ({feed_age_min:.0f} মিনিট পুরনো)" if feed_age_min is not None and feed_status != "live" else ""
    if "billing artifact" in pattern:
        raw = (
            f"{dma_id}: বিলিং ব্যাচ সংক্রান্ত অসঙ্গতি সন্দেহ — যাচাই প্রয়োজন। "
            f"রাতের প্রবাহ স্বাভাবিকের কাছাকাছি ({nf_latest:.1f} বনাম {nf_base:.1f} কি.লি./ঘণ্টা)। "
            f"মাঠপর্যায়ে দল পাঠানোর আগে এনআরডব্লিউ বিশ্লেষকের পর্যালোচনা প্রয়োজন।"
        )
    elif "report-driven" in pattern:
        raw = (
            f"{dma_id}: নাগরিক অভিযোগের ঘনত্ব ({rep_unique}টি স্বতন্ত্র দল), তবে মিটারের রাতের প্রবাহ "
            f"{nf_latest:.1f} কি.লি./ঘণ্টা (স্বাভাবিক {nf_base:.1f})। চাপ ফিড: {status_bn}{age_txt}। "
            f"নিশ্চিত নয় — আগে অ্যাকোস্টিক যাচাই প্রয়োজন।"
        )
    else:
        raw = (
            f"{dma_id}: সন্দেহজনক পানি অপচয় — যাচাই প্রয়োজন। "
            f"রাতের প্রবাহ {nf_latest:.1f} কি.লি./ঘণ্টা, স্বাভাবিক {nf_base:.1f} (প্রায় {ratio:.1f} গুণ)। "
            f"চাপ ফিড: {status_bn}{age_txt}। নিশ্চিত নয় — যাচাই ছাড়া খনন করবেন না।"
        )
    return ensure_safe_text(
        raw,
        fallback=f"{dma_id}: অস্বাভাবিক প্রবাহ প্যাটার্ন সন্দেহ — যাচাই প্রয়োজন।",
    )


def _minutes_between(t_old: str | None, t_new: str | None) -> float | None:
    if not t_old or not t_new:
        return None
    try:
        a = dt.datetime.fromisoformat(t_old.replace("Z", "+00:00"))
        b = dt.datetime.fromisoformat(t_new.replace("Z", "+00:00"))
        return round(max(0.0, (b - a).total_seconds() / 60.0), 1)
    except Exception:
        return None


def fuse(
    dma_id: str,
    role_outs: list[RoleOut],
    freshness: FreshnessInfo,
    has_open_case: bool = False,
) -> dict[str, Any]:
    """Pure fusion policy over role outputs and per-DMA freshness."""
    by_role = {r["role"]: r for r in role_outs}
    avail = [r for r in role_outs if r["available"]]
    gaps = [r["role"] for r in role_outs if not r["available"]]

    total_w = sum(ROLE_WEIGHTS.values())
    weighted_sum = sum(r["score"] * ROLE_WEIGHTS.get(r["role"], 0.0) for r in avail)
    priority_score = weighted_sum / max(1e-9, total_w)

    factors: list[FactorItem] = []
    for role_name in ROLES:
        r = by_role.get(role_name)
        w = ROLE_WEIGHTS[role_name]
        val = r["score"] if (r and r["available"]) else 0.0
        factors.append(
            {
                "key": role_name,
                "label": role_name.capitalize(),
                "value": round(val, 3),
                "weight": w,
                "contribution": round(val * w, 4),
            }
        )

    temporal = by_role.get("temporal")
    reports = by_role.get("reports")
    hydraulic = by_role.get("hydraulic")

    # Coverage-discounted confidence (missing roles drop certainty instead of inflating)
    cov_factor = (len(avail) / float(len(ROLES))) ** 0.5 if ROLES else 1.0
    if avail:
        role_conf = sum(r["confidence"] * ROLE_WEIGHTS.get(r["role"], 0.0) for r in avail) / max(
            1e-9, sum(ROLE_WEIGHTS.get(r["role"], 0.0) for r in avail)
        )
    else:
        role_conf = 0.15
    conf = role_conf * cov_factor

    # All-roles-down or temporal-down degraded guard
    if not avail or (len(gaps) >= 3):
        next_step = ensure_safe_text(
            "Manual review required — intelligence services degraded (needs verification)"
        )
        return {
            "priority_score": round(priority_score, 4),
            "pattern": "degraded fallback ranking",
            "confidence": round(min(0.25, conf), 3),
            "review_required": True,
            "rank_frozen": freshness["stale"],
            "factors": factors,
            "gaps": gaps,
            "alternatives": ["wait for role service recovery"],
            "next_step": next_step,
            "conflict": False,
        }

    # Billing artifact short-circuit (Scenario A)
    if temporal and temporal["available"] and temporal["pattern"] == "billing_artifact":
        next_step = ensure_safe_text("NRW analyst review — confirm billing batch (no field dispatch)")
        return {
            "priority_score": round(min(0.18, priority_score), 4),
            "pattern": "billing artifact (needs verification)",
            "confidence": 0.15,
            "review_required": True,
            "rank_frozen": freshness["stale"],
            "factors": factors,
            "gaps": gaps,
            "alternatives": ["recheck meter batch export", "compare next daily inflow"],
            "next_step": next_step,
            "conflict": False,
        }

    review = len(gaps) > 0
    conflict = False
    alts: list[str] = []

    t_score = temporal["score"] if (temporal and temporal["available"]) else 0.0
    r_score = reports["score"] if (reports and reports["available"]) else 0.0
    h_avail = bool(hydraulic and hydraulic["available"])

    if r_score >= 0.55 and t_score < 0.30:
        conflict = True
        conf *= 0.50
        review = True
        pattern = "report-driven suspicion (needs verification)"
        next_step = "Verification-first — acoustic survey / field check (SCADA flat)"
        alts.append("await SCADA night-flow confirmation")
    elif temporal and temporal["available"] and temporal["pattern"] == "combined_heat_and_leak":
        pattern = "suspected physical loss + heat demand surge"
        next_step = "Acoustic survey — verify physical loss component alongside seasonal demand surge"
        alts.append("compare night-flow residual after heat peak")
    elif t_score >= 0.38 or (temporal and temporal["pattern"] == "physical_loss"):
        pattern = "suspected physical loss"
        next_step = "Acoustic crew — verify suspected loss before excavation"
        alts.append("step-test isolation if acoustic inconclusive")
    elif temporal and temporal["available"] and temporal["pattern"] == "demand_surge":
        pattern = "unusual pattern — heat/demand surge"
        next_step = "Monitor 24h — verify demand surge vs night flow"
        alts.append("review consumption baseline")
    else:
        pattern = "baseline monitoring (low suspected risk)"
        next_step = "Routine monitoring — verify only if new signals arrive"

    if t_score >= 0.38 and not h_avail:
        alts.append("install/check temporary pressure logger (no sensor feed)")

    # Scenario C per-DMA freshness gate (never broadcast global flag onto live DMAs)
    rank_frozen = False
    if freshness["feed_status"] == "stale":
        conf = min(conf * 0.60, 0.55)
        review = True
        rank_frozen = True
        alts.append("wait for live pressure feed before excavation")
    elif freshness["feed_status"] == "offline":
        conf = min(conf * 0.30, 0.35)
        review = True
        rank_frozen = True
        next_step = "Manual review — pressure feed offline (needs verification)"
        alts.append("dispatch sensor check / wait for telemetry recovery")

    review = review or (conf < _MIN_CONF_FOR_NO_REVIEW)

    next_step = ensure_safe_text(next_step)
    pattern = ensure_safe_text(pattern, fallback="unusual pattern — needs verification")
    return {
        "priority_score": round(priority_score, 4),
        "pattern": pattern,
        "confidence": round(conf, 3),
        "review_required": bool(review),
        "rank_frozen": rank_frozen,
        "factors": factors,
        "gaps": gaps,
        "alternatives": alts,
        "next_step": next_step,
        "conflict": conflict,
    }


def _safe_eval_role(
    role_name: str,
    faults: dict[str, str],
    fn,
    dma_id: str,
) -> RoleOut:
    if faults.get(role_name) == "down" or faults.get("model") == "down":
        _FUSION_METRICS["role_failures"] += 1
        _emit_event("role_failure", role=role_name, dma_id=dma_id, reason="fault_down")
        return {
            "role": role_name,
            "dma_id": dma_id,
            "available": False,
            "score": 0.0,
            "confidence": 0.0,
            "pattern": None,
            "evidence": [],
            "meta": {"fault": "simulated_down"},
        }
    try:
        return fn()
    except Exception as exc:
        _FUSION_METRICS["role_failures"] += 1
        _emit_event("role_failure", role=role_name, dma_id=dma_id, reason=type(exc).__name__)
        return {
            "role": role_name,
            "dma_id": dma_id,
            "available": False,
            "score": 0.0,
            "confidence": 0.0,
            "pattern": None,
            "evidence": [],
            "meta": {"error": type(exc).__name__},
        }


def recompute_and_persist(con: sqlite3.Connection) -> list[QueueItem]:
    """Evaluate all 4 roles + fusion across all 8 DMAs, allocate crew capacity, and materialize queue."""
    global _LAST_GOOD_QUEUE, _LAST_GOOD_TS
    import time

    cur_as_of = as_of(con)
    faults = get_faults(con)
    applied = get_applied_scenarios(con)
    run_id = uuid.uuid4().hex[:12]

    dmas = con.execute(
        "SELECT dma_id, name, zone_code, centroid_lat, centroid_lon, has_geometry FROM dmas ORDER BY dma_id"
    ).fetchall()

    # Check if Scenario C rank snapshots exist
    snap_rows = con.execute(
        "SELECT dma_id, rank FROM rank_snapshots WHERE scenario = 'C'"
    ).fetchall()
    c_snaps = {r["dma_id"]: int(r["rank"]) for r in snap_rows}

    cap_snap = get_crew_capacity_snapshot(con, cur_as_of)
    slots_free = int(cap_snap["slots_free"])
    avail_crew_ids = [c["crew_id"] for c in cap_snap["crews"]]

    con.execute("DELETE FROM role_outputs WHERE run_id != ?", (run_id,))
    raw_items: list[QueueItem] = []

    for dma in dmas:
        did = dma["dma_id"]
        t_out = _safe_eval_role("temporal", faults, lambda: evaluate_temporal(con, did, cur_as_of), did)
        t_znf = float(t_out["meta"].get("z_nf", 0.0)) if t_out["available"] else 0.0
        t_loss = float(t_out["meta"].get("apparent_loss_kl", 0.0)) if t_out["available"] else 0.0
        t_bill = t_out["pattern"] == "billing_artifact"

        h_out = _safe_eval_role("hydraulic", faults, lambda: evaluate_hydraulic(con, did, cur_as_of, t_znf), did)
        r_out = _safe_eval_role("reports", faults, lambda: evaluate_reports(con, did, cur_as_of), did)
        r_uniq = int(r_out["meta"].get("unique", 0)) if r_out["available"] else 0

        # If model service is faulted down, fall back to deterministic impact-only ranker (PS §10)
        if faults.get("impact") == "down":
            i_out = _safe_eval_role("impact", faults, lambda: evaluate_impact(con, did, cur_as_of, t_loss, r_uniq, t_bill), did)
        else:
            i_out = evaluate_impact(con, did, cur_as_of, t_loss, r_uniq, t_bill)

        role_outs = [t_out, h_out, r_out, i_out]
        for ro in role_outs:
            con.execute(
                "INSERT INTO role_outputs(run_id, dma_id, role, available, score, confidence, pattern, evidence_json, meta_json, ts) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    did,
                    ro["role"],
                    1 if ro["available"] else 0,
                    ro["score"],
                    ro["confidence"],
                    ro["pattern"],
                    json.dumps(ro["evidence"], ensure_ascii=False),
                    json.dumps(ro["meta"], ensure_ascii=False),
                    cur_as_of,
                ),
            )

        # Freshness info: pin 3 timestamps separately (feed_age_min, obs_age_min, flag_ts)
        pstat = con.execute(
            "SELECT feed_status, last_live_at, applied_at FROM pressure_status WHERE dma_id = ?",
            (did,),
        ).fetchone()
        obs_row = con.execute(
            "SELECT ts, night_flow_kl_h FROM observations WHERE dma_id = ? AND source != 'extended_baseline' ORDER BY ts DESC LIMIT 1",
            (did,),
        ).fetchone()
        obs_ts = obs_row["ts"] if obs_row else None
        nf_latest = float(obs_row["night_flow_kl_h"]) if obs_row else 0.0
        nf_base = float(t_out["meta"].get("baseline_nf_median", nf_latest)) if t_out["available"] else nf_latest
        feed_status = pstat["feed_status"] if pstat else "live"
        last_live_at = pstat["last_live_at"] if pstat else obs_ts
        flag_ts = pstat["applied_at"] if pstat else None
        feed_age = _minutes_between(last_live_at, flag_ts or cur_as_of)
        obs_age = _minutes_between(obs_ts, cur_as_of)

        freshness: FreshnessInfo = {
            "feed_status": feed_status,
            "last_live_at": last_live_at,
            "obs_ts": obs_ts,
            "flag_ts": flag_ts,
            "feed_age_minutes": feed_age,
            "obs_age_minutes": obs_age,
            "stale": feed_status in ("stale", "offline"),
        }

        case_row = con.execute(
            "SELECT case_id, wo_id, status, owner_role, assigned_crew_id, next_step "
            "FROM cases WHERE dma_id = ? ORDER BY updated_at DESC LIMIT 1",
            (did,),
        ).fetchone()
        case_summary = (
            {
                "case_id": case_row["case_id"],
                "wo_id": case_row["wo_id"],
                "status": case_row["status"],
                "owner_role": case_row["owner_role"],
                "assigned_crew_id": case_row["assigned_crew_id"],
                "next_step": case_row["next_step"],
            }
            if case_row
            else None
        )

        fused = fuse(did, role_outs, freshness, has_open_case=bool(case_row and case_row["status"] != "closed"))
        if fused["conflict"]:
            _FUSION_METRICS["conflicts"] += 1
            _emit_event("fusion_conflict", dma_id=did, pattern=fused["pattern"], confidence=fused["confidence"])

        all_ev = [e for ro in role_outs for e in ro["evidence"]]
        if r_out["available"]:
            rep_meta = r_out["meta"]
        else:
            # H5: Serve real DB 24h report counts even when reports NLP role is faulted down
            r_rows = con.execute(
                "SELECT ts, duplicate_of, semantic_ambiguous FROM reports WHERE dma_id = ? AND ts <= ?",
                (did, cur_as_of),
            ).fetchall()
            recent_r = [rr for rr in r_rows if (_minutes_between(rr["ts"], cur_as_of) or 1e9) <= 24.0 * 60.0]
            raw_c = len(recent_r)
            dup_c = sum(1 for rr in recent_r if rr["duplicate_of"])
            amb_c = sum(1 for rr in recent_r if int(rr["semantic_ambiguous"] or 0) == 1)
            rep_meta = {
                "raw": raw_c,
                "explicit_dups": dup_c,
                "unique": max(0, raw_c - dup_c - amb_c),
                "ambiguous": amb_c,
            }

        item: QueueItem = {
            "dma_id": did,
            "name": dma["name"],
            "zone_code": dma["zone_code"],
            "has_geometry": bool(dma["has_geometry"]),
            "centroid_lat": float(dma["centroid_lat"]),
            "centroid_lon": float(dma["centroid_lon"]),
            "rank": 0,
            "priority_score": fused["priority_score"],
            "pattern": fused["pattern"],
            "confidence": fused["confidence"],
            "review_required": fused["review_required"],
            "freshness": freshness,
            "factors": fused["factors"],
            "evidence": all_ev,
            "gaps": fused["gaps"],
            "alternatives": fused["alternatives"],
            "next_step": fused["next_step"],
            "alert_bn": _build_bangla_alert(
                did,
                fused["pattern"],
                nf_latest,
                nf_base,
                feed_status,
                feed_age,
                int(rep_meta.get("unique", 0)),
            ),
            "capacity": {
                "slots_free": slots_free,
                "available_crews": avail_crew_ids,
                "assigned_crew_id": case_row["assigned_crew_id"] if case_row else None,
                "blocked": False,
            },
            "report_summary": {
                "raw": int(rep_meta.get("raw", 0)),
                "explicit_dups": int(rep_meta.get("explicit_dups", 0)),
                "unique": int(rep_meta.get("unique", 0)),
                "ambiguous": int(rep_meta.get("ambiguous", 0)),
            },
            "case": case_summary,
            "rank_frozen": fused["rank_frozen"],
            "as_of": cur_as_of,
            "policy_version": POLICY_VERSION,
        }
        raw_items.append(item)

    # Sort by priority_score descending; if Scenario C froze ranks for stale/offline DMAs, preserve snapshot tie/rank
    raw_items.sort(key=lambda x: (-x["priority_score"], x["dma_id"]))
    if "C" in applied and c_snaps:
        # Keep frozen DMAs anchored at their snapshot order while updating non-frozen ones cleanly
        for it in raw_items:
            if it["rank_frozen"] and it["dma_id"] in c_snaps:
                it["rank"] = c_snaps[it["dma_id"]]

    # Assign clean unique 1..N ranks honoring frozen positions first
    used_ranks = {it["rank"] for it in raw_items if it["rank"] > 0}
    next_r = 1
    for it in raw_items:
        if it["rank"] == 0:
            while next_r in used_ranks:
                next_r += 1
            it["rank"] = next_r
            used_ranks.add(next_r)
    raw_items.sort(key=lambda x: (x["rank"], x["dma_id"]))

    # Greedy capacity allocation over CREW-N1 free slots
    rem_slots = slots_free
    for it in raw_items:
        is_artifact = "billing artifact" in it["pattern"]
        already_assigned = bool(it["case"] and it["case"]["assigned_crew_id"] and it["case"]["status"] not in ("closed", "resolved"))
        if is_artifact:
            it["capacity"]["blocked"] = False
            continue
        if already_assigned:
            it["capacity"]["blocked"] = False
            continue
        if rem_slots > 0 and it["priority_score"] >= 0.20:
            rem_slots -= 1
            it["capacity"]["blocked"] = False
        else:
            it["capacity"]["blocked"] = True
            if "queued — no crew capacity this shift" not in it["alternatives"]:
                it["alternatives"].append("queued — no crew capacity this shift")

    con.execute("DELETE FROM fusion_decisions")
    for it in raw_items:
        con.execute(
            "INSERT INTO fusion_decisions(dma_id, run_id, rank, priority_score, pattern, confidence, review_required, rank_frozen, payload_json, policy_version, ts) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                it["dma_id"],
                run_id,
                it["rank"],
                it["priority_score"],
                it["pattern"],
                it["confidence"],
                1 if it["review_required"] else 0,
                1 if it["rank_frozen"] else 0,
                json.dumps(it, ensure_ascii=False),
                POLICY_VERSION,
                cur_as_of,
            ),
        )
    con.commit()

    _LAST_GOOD_QUEUE = {
        "as_of": cur_as_of,
        "scenario": "+".join(applied) if applied else "baseline",
        "applied_scenarios": applied,
        "policy_version": POLICY_VERSION,
        "slots_free": slots_free,
        "items": raw_items,
    }
    _LAST_GOOD_TS = time.time()
    return raw_items


def get_cached_snapshot() -> tuple[dict[str, Any] | None, float | None]:
    return _LAST_GOOD_QUEUE, _LAST_GOOD_TS


def fusion_metrics() -> dict[str, int]:
    return dict(_FUSION_METRICS)
