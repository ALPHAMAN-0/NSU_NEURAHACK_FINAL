"""Citizen reports role (doc/04 section 5). Shared across DMAs: the role decides where each report is.

Steps: normalise -> detect language -> locate (hint, landmark, alias in text, coordinates; never
guess) -> classify (bilingual keywords) -> dedup (explicit, social repost, char n-gram TF-IDF) ->
cluster per DMA in the 6 h before that DMA's evaluation time. A viral post moves the score little:
social reports weigh 0.5 and a duplicate group counts once (CAP-03).
"""
from __future__ import annotations

from typing import Any

from nrw.contracts.role_io import Pattern, RoleOutput, ScoreRequest, UnresolvedReport
from nrw.intelligence import text as tx
from nrw.intelligence.series import haversine_m, ts


class _UnionFind:
    def __init__(self, keys):
        self.parent = {k: k for k in keys}

    def find(self, k):
        while self.parent[k] != k:
            self.parent[k] = self.parent[self.parent[k]]
            k = self.parent[k]
        return k

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def locate(report, dma_ids: set[str], gazetteer, centroids, p) -> dict[str, Any]:
    """Every step whose input is present is evaluated. Disagreement or ambiguity -> needs_review."""
    steps: dict[str, set[str]] = {}
    if report.dma_id_hint and report.dma_id_hint in dma_ids:
        steps["dma_id_hint"] = {report.dma_id_hint}
    if report.landmark:
        lm = tx.normalise(report.landmark)
        exact = {g.dma_id for g in gazetteer
                 if lm in {tx.normalise(a) for a in [g.landmark, *g.aliases.split("|")]}}
        if not exact:
            exact = {g.dma_id for g in gazetteer
                     if any(tx.ngram_similarity(lm, a) >= p["landmark_similarity"] for a in [g.landmark, *g.aliases.split("|")])}
        if exact:
            steps["landmark"] = exact
    text_norm = tx.normalise(report.text)
    in_text = {g.dma_id for g in gazetteer
               if any(tx.alias_in_text(a, text_norm) for a in [g.landmark, *g.aliases.split("|")] if a)}
    if in_text:
        steps["alias_in_text"] = in_text
    if report.lat is not None and report.lon is not None:
        near = {d for d, (lat, lon) in centroids.items()
                if haversine_m(report.lat, report.lon, lat, lon) <= p["coordinate_radius_m"]}
        if near:
            steps["coordinates"] = near
    candidates = set().union(*steps.values()) if steps else set()
    if not steps:
        return {"dma_id": None, "status": "needs_review", "reason": "no_location_match", "candidates": []}
    if any(len(v) > 1 for v in steps.values()) or len(candidates) > 1:
        return {"dma_id": None, "status": "needs_review", "reason": "ambiguous_or_conflicting_location",
                "candidates": sorted(candidates)}
    return {"dma_id": next(iter(candidates)), "status": "located", "located_by": sorted(steps)}


def score_all(request: ScoreRequest, params: dict[str, Any], prior: dict) -> tuple[dict[str, RoleOutput], dict]:
    p = params["citizen"]
    max_conf = params["max_confidence"]
    dma_ids = {d.dma_id for d in request.shared.dma_master}
    centroids = {d.dma_id: (d.centroid_lat, d.centroid_lon) for d in request.shared.dma_master}
    gazetteer = request.shared.gazetteer
    reports = sorted(request.shared.citizen_reports, key=lambda r: (r.ts, r.report_id))

    info: dict[str, dict[str, Any]] = {}
    for r in reports:
        loc = locate(r, dma_ids, gazetteer, centroids, p)
        info[r.report_id] = {
            "report_id": r.report_id, "ts": r.ts, "channel": r.channel, "landmark": r.landmark,
            "supplied_language": r.language, "language": tx.detect_language(r.text),
            "script": tx.script_of(r.text),
            "category": tx.classify(r.text, p["keyword_gap_words"], p["negation_window_words"]),
            "dma_id": loc["dma_id"], "location_status": loc["status"],
            "located_by": loc.get("located_by", []), "candidates": loc.get("candidates", []),
            "duplicate_of": r.duplicate_of,
        }

    # Dedup: (a) explicit, (b) social repost, (c) char n-gram TF-IDF. Windows chain via union-find.
    tfidf = tx.TfIdf({r.report_id: r.text for r in reports}, p["tfidf_ngram_min"], p["tfidf_ngram_max"])
    uf = _UnionFind([r.report_id for r in reports])
    rule_of: dict[str, str] = {}
    window_s = p["dedup_window_min"] * 60
    for i, a in enumerate(reports):
        ia = info[a.report_id]
        if a.duplicate_of and a.duplicate_of in info:
            uf.union(a.report_id, a.duplicate_of)
            rule_of[a.report_id] = "explicit"
        for b in reports[i + 1:]:
            ib = info[b.report_id]
            if abs((ts(b.ts) - ts(a.ts)).total_seconds()) > window_s:
                continue
            if not ia["dma_id"] or ia["dma_id"] != ib["dma_id"]:
                continue
            if a.channel == "social" and b.channel == "social" and ia["category"] == ib["category"]:
                if uf.find(a.report_id) != uf.find(b.report_id):
                    uf.union(a.report_id, b.report_id)
                    rule_of.setdefault(b.report_id, "social_repost")
            elif (a.channel == b.channel and ia["script"] == ib["script"]
                  and tfidf.cosine(a.report_id, b.report_id) >= p["tfidf_threshold"]):
                if uf.find(a.report_id) != uf.find(b.report_id):
                    uf.union(a.report_id, b.report_id)
                    rule_of.setdefault(b.report_id, "text_similarity")
    for rid in info:
        info[rid]["group_id"] = uf.find(rid)
        info[rid]["dedup_rule"] = rule_of.get(rid)

    outputs: dict[str, RoleOutput] = {}
    window_h = p["cluster_window_h"]
    for bundle in request.dmas:
        eval_t = ts(bundle.evaluation_time)
        in_window = [info[r.report_id] for r in reports
                     if info[r.report_id]["dma_id"] == bundle.dma_id
                     and 0 <= (eval_t - ts(r.ts)).total_seconds() <= window_h * 3600]
        supply = [x for x in in_window if x["category"] in tx.SUPPLY_CATEGORIES]
        groups: dict[str, list[dict]] = {}
        for x in supply:
            groups.setdefault(x["group_id"], []).append(x)
        u = sum(max(p["channel_weight"].get(m["channel"], 1.0) for m in members) for members in groups.values())
        raw, distinct = len(supply), len(groups)
        social = sum(1 for x in in_window if x["channel"] == "social")
        social_share = social / len(in_window) if in_window else 0.0
        conf = p["confidence_no_reports"] if not in_window else max(
            p["confidence_floor"], p["confidence_base"] - p["confidence_social_penalty"] * social_share)
        patterns = []
        explicit = sum(1 for x in supply if x["dedup_rule"] == "explicit")
        inferred = raw - distinct - explicit
        if distinct >= p["cluster_min_distinct"]:
            channel_mix: dict[str, int] = {}
            for x in supply:
                channel_mix[x["channel"]] = channel_mix.get(x["channel"], 0) + 1
            landmarks = [x["landmark"] for x in supply if x["landmark"]]
            patterns.append(Pattern(type="report_cluster", evidence={
                "raw_count": raw, "distinct_count": distinct, "explicit_duplicates": explicit,
                "inferred_duplicates": max(0, inferred), "window_h": window_h,
                "window_start": min(x["ts"] for x in supply), "window_end": max(x["ts"] for x in supply),
                "channel_mix": channel_mix, "social_share": round(social_share, 2),
                "landmark": max(set(landmarks), key=landmarks.count) if landmarks else None,
                "report_ids": [x["report_id"] for x in supply],
                "categories": sorted({x["category"] for x in supply})}))
        outputs[bundle.dma_id] = RoleOutput(
            status="ok", score=round(min(1.0, u / p["score_full_u"]), 4), confidence=round(min(max_conf, conf), 4),
            patterns=patterns,
            assumptions=[] if in_window else ["no citizen reports in the window"],
            details={"raw_supply_count_6h": raw, "distinct_count": distinct, "weighted_u": round(u, 2),
                     "social_share": round(social_share, 2), "reports_in_window": len(in_window),
                     "reports": [{k: x[k] for k in ("report_id", "ts", "channel", "language", "supplied_language",
                                                     "category", "located_by", "group_id", "dedup_rule")}
                                 for x in in_window]})

    unresolved = [UnresolvedReport(report_id=x["report_id"], candidate_dma_ids=x["candidates"],
                                   reason="needs_review")
                  for x in info.values() if x["location_status"] == "needs_review"]
    return outputs, {"unresolved_reports": unresolved, "annotations": info}
