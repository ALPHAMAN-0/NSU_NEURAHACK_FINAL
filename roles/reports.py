"""Role 3: Citizen Report NLP, Cross-Lingual Deduplication, Clustering & Ambiguity Guard.

Reuses `src/guard.py::near_dup_mask` + cross-lingual BN/Banglish/EN alias axes inside
a 6h rolling window, while routing ambiguous landmarks ('Mirpur') or semantic negations
('জলাবদ্ধতা না পানি নেই') to human review without inflating burst counts.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer

from app.contract import EvidenceItem, RoleOut
from src.guard import near_dup_mask

_NO_WATER_RE = re.compile(r"(পানি\s*নেই|পানি\s*আসে\s*না|no\s*water|line\s*dry|pani\s*nai|dry)", re.I)
_LOW_PRESSURE_RE = re.compile(r"((চাপ|pressure|chap).{0,24}(কম|low|kom|trickle))|((কম|low|kom).{0,24}(চাপ|pressure|chap))|(matro\s*trickle)", re.I)


def _hours_diff(t1: str, t2: str) -> float:
    d1 = dt.datetime.fromisoformat(t1.replace("Z", "+00:00"))
    d2 = dt.datetime.fromisoformat(t2.replace("Z", "+00:00"))
    return abs((d2 - d1).total_seconds()) / 3600.0


def _intent_axis(text_norm: str) -> str:
    if _NO_WATER_RE.search(text_norm):
        return "no_water"
    if _LOW_PRESSURE_RE.search(text_norm):
        return "low_pressure"
    return "other"


def _cluster_dma_reports(rows: list[sqlite3.Row]) -> dict[str, Any]:
    """Deduplicate reports by explicit `duplicate_of`, MinHash (`near_dup_mask`), and semantic axis in 6h."""
    raw_count = len(rows)
    if raw_count == 0:
        return {"raw": 0, "explicit_dups": 0, "unique": 0, "ambiguous": 0, "clusters": [], "top_terms": []}

    explicit_dups = sum(1 for r in rows if r["duplicate_of"])
    ambiguous = sum(1 for r in rows if int(r["semantic_ambiguous"] or 0) == 1)

    candidates = [r for r in rows if not r["duplicate_of"] and int(r["semantic_ambiguous"] or 0) == 0]
    clusters: list[list[sqlite3.Row]] = []

    for r in candidates:
        placed = False
        ax_r = _intent_axis(r["text_norm"])
        for cl in clusters:
            anchor = cl[0]
            if _hours_diff(anchor["ts"], r["ts"]) > 6.0:
                continue
            ax_a = _intent_axis(anchor["text_norm"])
            # 1) Reuse Wave-2 MinHash near-duplicate detector for same-script near-duplicates
            is_minhash_dup = not near_dup_mask([anchor["text_norm"]], [r["text_norm"]], thr=0.65, k=4)[0]
            # 2) Cross-lingual collapse along pressure-low axis (e.g. RPT-B-0004 <-> RPT-B-0007)
            same_pressure_axis = ax_r == "low_pressure" and ax_a == "low_pressure"
            if is_minhash_dup or same_pressure_axis:
                cl.append(r)
                placed = True
                break
        if not placed:
            clusters.append([r])

    # Extract concise TF-IDF keywords for operator evidence (never raw PII)
    top_terms: list[str] = []
    if len(candidates) >= 2:
        try:
            vec = TfidfVectorizer(ngram_range=(1, 2), max_features=32, token_pattern=r"(?u)\b\w+\b")
            X = vec.fit_transform([r["text_norm"] for r in candidates])
            scores = X.sum(axis=0).A1
            terms = vec.get_feature_names_out()
            order = scores.argsort()[::-1][:4]
            top_terms = [str(terms[i]) for i in order if scores[i] > 0]
        except Exception:
            top_terms = []

    return {
        "raw": raw_count,
        "explicit_dups": explicit_dups,
        "unique": len(clusters),
        "ambiguous": ambiguous,
        "clusters": clusters,
        "top_terms": top_terms,
    }


def evaluate_reports(con: sqlite3.Connection, dma_id: str, as_of_ts: str) -> RoleOut:
    # Look at active 24h window ending at as_of_ts (or all recent reports if burst occurred within 24h)
    all_dma_reports = con.execute(
        "SELECT report_id, ts, channel, text_norm, lang_label, lang_detected, duplicate_of, "
        "semantic_ambiguous, ambiguity_flag, source "
        "FROM reports WHERE dma_id = ? AND ts <= ? ORDER BY ts ASC",
        (dma_id, as_of_ts),
    ).fetchall()

    recent = [r for r in all_dma_reports if _hours_diff(r["ts"], as_of_ts) <= 24.0]
    summary = _cluster_dma_reports(recent)

    # Persist cluster_id assignments safely for inspection
    for idx, cl in enumerate(summary["clusters"]):
        cid = f"CL-{dma_id}-{idx + 1}"
        for r in cl:
            con.execute("UPDATE reports SET cluster_id = ? WHERE report_id = ?", (cid, r["report_id"]))

    # Baseline report rate per DMA (guarded floor = 0.5/day)
    hist_days = max(1, len({r["ts"][:10] for r in all_dma_reports}))
    base_rate = max(0.5, len(all_dma_reports) / max(1.0, float(hist_days)))
    if summary["raw"] <= 3:
        burst_z = max(0.0, (summary["unique"] - 0.5) / 1.0)
    else:
        burst_z = min(8.0, (summary["unique"] - min(1.0, base_rate * 0.4)) / 0.85)

    score = float(min(1.0, max(0.0, 0.60 * min(1.0, summary["unique"] / 4.0) + 0.40 * min(1.0, burst_z / 5.0))))
    if summary["raw"] == 0:
        score = 0.0

    ev: list[EvidenceItem] = []
    if summary["raw"] > 0:
        terms_txt = f" Top terms: {', '.join(summary['top_terms'])}." if summary["top_terms"] else ""
        ev.append(
            {
                "kind": "report_cluster",
                "text": (
                    f"{summary['raw']} reports in 24h ({summary['explicit_dups']} explicit dups, "
                    f"{summary['ambiguous']} semantic-ambiguous excluded) collapsed to {summary['unique']} unique cluster(s); "
                    f"burst_z={burst_z:.2f}.{terms_txt}"
                ),
                "refs": [{"table": "reports", "id": recent[0]["report_id"], "field": "cluster_id"}],
            }
        )

    conf = 0.80 if summary["raw"] >= 2 else (0.55 if summary["raw"] == 1 else 0.70)
    return {
        "role": "reports",
        "dma_id": dma_id,
        "available": True,
        "score": round(score, 4),
        "confidence": round(conf, 3),
        "pattern": "report_burst" if summary["unique"] >= 3 else None,
        "evidence": ev,
        "meta": {
            "raw": summary["raw"],
            "explicit_dups": summary["explicit_dups"],
            "unique": summary["unique"],
            "ambiguous": summary["ambiguous"],
            "burst_z": round(burst_z, 2),
        },
    }
