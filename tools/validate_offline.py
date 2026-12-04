"""Offline validation harness (doc/04 section 9, doc/12 section 5, AI-08, DLV-04, DAT-04).

Not part of the running system. It builds its own in-memory stores from the Data_Pack and
`data/generated/`, the same way the api does, and reports four things:

1. Tagged rows: for each of the 8 metric rows that carry a `ground_truth_tag`, the patterns the
   Temporal role raises with the evaluation time set to that row's `ts`, against the expected
   pattern. Also the patterns raised on generated rows and on untagged rows.
2. Holdout (DAT-04): `samples/holdout_injection.csv` completed as documented in doc/12 s5,
   injected into an in-memory store only, evaluated at its own `ts`.
3. Citizen recovery: the explicit `duplicate_of` links and the `dma_id_hint` values are hidden,
   and the harness counts how many the role recovers, plus the rule that found each duplicate.
   Language detection on the two Banglish reports labelled `en` (Q-03).
4. Role ablation (AI-01): the order recomputed with each role's term removed from the fused
   priority score, on the baseline and on the B+C demo state.

This is the only place outside `nrw/ingest/entities.py` that reads `ground_truth_tag`, and it reads
it straight from the CSV files: the running system never stores it (NO-08).

Usage:
    python tools/validate_offline.py                       # writes ops/evidence/validation/
    docker compose run --rm --no-deps api python tools/validate_offline.py
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import logging
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nrw.common.clock import fmt_ts, parse_ts  # noqa: E402
from nrw.common.config import get_settings  # noqa: E402
from nrw.common.policy import load_policy  # noqa: E402
from nrw.contracts.role_io import CitizenReport  # noqa: E402
from nrw.fusion import inputs  # noqa: E402
from nrw.fusion.recompute import compute  # noqa: E402
from nrw.ingest import baseline, pipeline, scenarios  # noqa: E402
from nrw.ingest.store import Store, current_epoch  # noqa: E402
from nrw.intelligence import text as tx  # noqa: E402
from nrw.intelligence.app import run_roles  # noqa: E402
from nrw.intelligence.roles import citizen, temporal  # noqa: E402

TAG = "ground_truth_tag"
ROLES = ("temporal", "hydraulic", "citizen", "impact")
EXPECTED_BY_TAG = {
    "physical_leak_onset": {"night_flow_uplift"},
    "billing_batch_artifact": {"billing_artifact"},
    "heat_demand_surge": {"demand_surge"},
    "ok": set(),
}
# doc/04 s9: the Scenario D 2025-12-03 row is expected to show both causes, whatever its single tag says.
EXPECTED_BY_DOC = {("DMA-MDP-007", "2025-12-03T00:00:00Z"): {"demand_surge", "night_flow_uplift"}}
TAGGED_FILES = (
    ("starter", "samples/dma_metrics.csv"),
    ("scenario_a", "scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv"),
    ("scenario_d", "scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv"),
)
ADJACENT_DAYS = 3        # untagged rows up to 3 days before a leak-onset tag are counted apart (doc/04 s9)
BANGLISH_LABELLED_EN = ("RPT-1010", "RPT-1020")
TEMPORAL_PATTERNS = ("night_flow_uplift", "billing_artifact", "demand_surge")


class LocalScoring:
    """Calls the four roles in this process (offline only; the api never imports role code)."""

    def __init__(self, policy: dict[str, Any]):
        self.policy = policy

    def score(self, request):
        return run_roles(request, frozenset(), self.policy)


def store_with(*scenario_ids: str) -> Store:
    store = Store(":memory:")
    baseline.load_baseline(store, "validation")
    for sid in scenario_ids:
        scenarios.replay(store, sid, "validation")
    return store


def read_csv(rel: str) -> list[dict[str, str]]:
    with open(get_settings().data_pack_dir / rel, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def temporal_at(conn, dma_id: str, at: str, policy: dict[str, Any]):
    bundle = inputs.build_bundle(conn, dma_id, at)
    return temporal.score_dma(bundle, policy["roles"]["temporal"], policy["roles"]["max_confidence"])


# ------------------------------------------------------------------ 1. tagged rows
def tagged_rows(policy: dict[str, Any]) -> dict[str, Any]:
    tagged = []
    for source, rel in TAGGED_FILES:
        for row in read_csv(rel):
            tag = (row.get(TAG) or "").strip()
            if tag:
                tagged.append({"source": source, "file": rel, "dma_id": row["dma_id"], "ts": row["ts"], "tag": tag})
    store = store_with("a", "d")       # A and D rows are evaluated in the state they were replayed into
    results = []
    with store.read() as conn:
        for t in tagged:
            out = temporal_at(conn, t["dma_id"], t["ts"], policy)
            detected = sorted(p.type for p in out.patterns)
            from_tag = EXPECTED_BY_TAG.get(t["tag"], set())
            from_doc = EXPECTED_BY_DOC.get((t["dma_id"], t["ts"]), from_tag)
            results.append({**t, "expected_from_tag": sorted(from_tag), "expected_doc04": sorted(from_doc),
                            "detected": detected, "match_tag": from_tag <= set(detected),
                            "match_doc04": from_doc <= set(detected), "temporal_score": out.score,
                            "temporal_confidence": out.confidence,
                            "evaluated_ts": out.details.get("evaluated_ts")})
        onset = {}
        for t in tagged:
            if t["tag"] == "physical_leak_onset":
                onset.setdefault(t["dma_id"], []).append(parse_ts(t["ts"]))
        tagged_keys = {(t["dma_id"], t["ts"]) for t in tagged}
        classes: dict[str, dict[str, Any]] = {}
        untagged_hits = []
        rows = conn.execute("SELECT dma_id, ts, row_origin FROM dma_metrics WHERE is_intraday = 0 ORDER BY dma_id, ts")
        for r in rows.fetchall():
            if (r["dma_id"], r["ts"]) in tagged_keys:
                continue
            day = parse_ts(r["ts"])
            near = any(timedelta(0) < (o - day) <= timedelta(days=ADJACENT_DAYS) for o in onset.get(r["dma_id"], []))
            cls = "generated" if r["row_origin"] == "generated" else (
                "untagged_before_leak_onset" if near else "untagged_other")
            found = [p.type for p in temporal_at(conn, r["dma_id"], r["ts"], policy).patterns]
            c = classes.setdefault(cls, {"rows": 0, **{p: 0 for p in TEMPORAL_PATTERNS}})
            c["rows"] += 1
            for p in found:
                c[p] = c.get(p, 0) + 1
            if found and cls != "generated":
                untagged_hits.append({"dma_id": r["dma_id"], "ts": r["ts"], "class": cls, "row_origin": r["row_origin"],
                                      "patterns": found})
    store.close()
    return {"rows": results, "rows_total": len(results),
            "matched_tag": sum(r["match_tag"] for r in results), "matched_doc04": sum(r["match_doc04"] for r in results),
            "other_rows": classes, "untagged_rows_with_patterns": untagged_hits,
            "adjacent_days": ADJACENT_DAYS}


# ------------------------------------------------------------------ 2. holdout
def holdout(policy: dict[str, Any]) -> dict[str, Any]:
    store = store_with()
    rows = read_csv("samples/holdout_injection.csv")
    completed = []
    with store.read() as conn:
        for h in rows:
            day_before = fmt_ts(parse_ts(h["ts"]) - timedelta(days=1))
            src = conn.execute("SELECT metered_consumption_kl, inflow_kl FROM dma_metrics WHERE dma_id = ? AND ts = ?"
                               " AND row_origin = 'starter'", (h["dma_id"], day_before)).fetchone()
            completed.append({"dma_id": h["dma_id"], "ts": h["ts"], "night_flow_kl_h": float(h["night_flow_kl_h"]),
                              "metered_consumption_kl": src["metered_consumption_kl"], "inflow_kl": src["inflow_kl"],
                              "data_quality_flags": "ok", "completed_from": day_before, "tag": h[TAG]})
    lines = ["dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags"]
    lines += [f'{c["dma_id"]},{c["ts"]},{c["metered_consumption_kl"]},{c["night_flow_kl_h"]},{c["inflow_kl"]},ok'
              for c in completed]
    with store.write() as conn:
        batch = pipeline.ingest_bytes(conn, "dma_metrics", ("\n".join(lines) + "\n").encode(), "holdout_completed.csv",
                                      row_origin="upload", epoch=current_epoch(conn), source="validation",
                                      max_bytes=1 << 20)
    snap = compute(store.read, LocalScoring(policy), policy, "validation")
    results = []
    with store.read() as conn:
        for c in completed:
            out = temporal_at(conn, c["dma_id"], c["ts"], policy)
            detected = sorted(p.type for p in out.patterns)
            expected = EXPECTED_BY_TAG.get(c["tag"], set())
            rec = snap.record(c["dma_id"]) if snap else None
            uplift = next((p.evidence for p in out.patterns if p.type == "night_flow_uplift"), None)
            results.append({**c, "rdm06_night_below_hourly_inflow": c["night_flow_kl_h"] < c["inflow_kl"] / 24,
                            "expected": sorted(expected), "detected": detected,
                            "match": expected == set(detected) if not expected else expected <= set(detected),
                            "uplift_evidence": uplift, "fused_rank": rec["rank"] if rec else None,
                            "fused_score": rec["priority_score"] if rec else None,
                            "fused_confidence": rec["confidence"] if rec else None})
    store.close()
    return {"accepted": batch.accepted, "rejected": batch.rejected, "as_of_after": snap.as_of if snap else None,
            "store": "in-memory only, row_origin=upload; never loaded into the running system", "rows": results}


# ------------------------------------------------------------------ 3. citizen recovery
def citizen_recovery(policy: dict[str, Any]) -> dict[str, Any]:
    store = store_with("b")
    with store.read() as conn:
        as_of = conn.execute("SELECT MAX(ts) AS t FROM citizen_reports").fetchone()["t"]
        request = inputs.build_request(conn, as_of, {})
        all_reports = [CitizenReport(**{k: r[k] for k in ("report_id", "ts", "channel", "text", "language", "landmark",
                                                          "dma_id_hint", "lat", "lon", "duplicate_of")})
                       for r in conn.execute("SELECT * FROM citizen_reports ORDER BY ts, report_id")]
    store.close()
    visible = request.model_copy(update={"shared": request.shared.model_copy(update={"citizen_reports": all_reports})})
    hidden_reports = [r.model_copy(update={"duplicate_of": None, "dma_id_hint": None}) for r in all_reports]
    hidden = request.model_copy(update={"shared": request.shared.model_copy(update={"citizen_reports": hidden_reports})})
    _, seen = citizen.score_all(visible, policy["roles"], {})
    _, blind = citizen.score_all(hidden, policy["roles"], {})
    a_seen, a_blind = seen["annotations"], blind["annotations"]

    links = [(r.report_id, r.duplicate_of) for r in all_reports if r.duplicate_of]
    link_rows = [{"report_id": rid, "duplicate_of": target,
                  "recovered": a_blind[rid]["group_id"] == a_blind[target]["group_id"],
                  "rule_when_hidden": a_blind[rid]["dedup_rule"]} for rid, target in links]
    hints = [(r.report_id, r.dma_id_hint) for r in all_reports if r.dma_id_hint]
    hint_rows = []
    for rid, hint in hints:
        got = a_blind[rid]["dma_id"]
        hint_rows.append({"report_id": rid, "hint": hint, "located": got, "located_by": a_blind[rid]["located_by"],
                          "result": "recovered" if got == hint else ("needs_review" if got is None else "different_dma")})

    def rule_counts(ann):
        out: dict[str, int] = {}
        for x in ann.values():
            if x["dedup_rule"]:
                out[x["dedup_rule"]] = out.get(x["dedup_rule"], 0) + 1
        return out

    by_id = {r.report_id: r for r in all_reports}
    language = [{"report_id": rid, "supplied_label": by_id[rid].language, "detected": tx.detect_language(by_id[rid].text),
                 "expected": "banglish"} for rid in BANGLISH_LABELLED_EN if rid in by_id]
    mislabelled = sum(1 for x in a_seen.values() if x["language"] != x["supplied_language"])
    return {"reports": len(all_reports),
            "explicit_links": len(links), "links_recovered_when_hidden": sum(x["recovered"] for x in link_rows),
            "links": link_rows,
            "hints": len(hints), "hints_recovered_when_hidden": sum(x["result"] == "recovered" for x in hint_rows),
            "hint_results": {k: sum(1 for x in hint_rows if x["result"] == k)
                             for k in ("recovered", "needs_review", "different_dma")},
            "hint_rows": hint_rows,
            "dedup_rule_counts_visible": rule_counts(a_seen), "dedup_rule_counts_hidden": rule_counts(a_blind),
            "language_checks": language, "language_label_disagreements": mislabelled}


# ------------------------------------------------------------------ 4. ablation
def ablation(policy: dict[str, Any]) -> dict[str, Any]:
    client = LocalScoring(policy)
    states = {}
    for label, sids in (("baseline", ()), ("baseline_b_c", ("b", "c"))):
        store = store_with(*sids)
        full = compute(store.read, client, policy, "validation")
        base_rank = {r["dma_id"]: r["rank"] for r in full.records}
        base_score = {r["dma_id"]: r["priority_score"] for r in full.records}
        top2 = [r["dma_id"] for r in full.records[:2]]
        per_role = {}
        for role in ROLES:
            p = copy.deepcopy(policy)
            p["fusion"]["weights"][role] = 0.0
            snap = compute(store.read, client, p, "validation")
            rank = {r["dma_id"]: r["rank"] for r in snap.records}
            score = {r["dma_id"]: r["priority_score"] for r in snap.records}
            moved = {d: rank[d] - base_rank[d] for d in rank if rank[d] != base_rank[d]}
            per_role[role] = {
                "order": [r["dma_id"] for r in snap.records], "order_changed": bool(moved), "moved": moved,
                "footrule": sum(abs(rank[d] - base_rank[d]) for d in rank),
                "top2": [r["dma_id"] for r in snap.records[:2]],
                "top2_changed": [r["dma_id"] for r in snap.records[:2]] != top2,
                "max_score_drop": round(max(base_score[d] - score[d] for d in score), 2),
                "mean_abs_score_change": round(sum(abs(base_score[d] - score[d]) for d in score) / len(score), 2)}
        states[label] = {"as_of": full.as_of, "order": [r["dma_id"] for r in full.records], "top2": top2,
                         "weights": policy["fusion"]["weights"], "roles": per_role}
        store.close()
    return states


def all_roles_move_order(ablation_result: dict[str, Any]) -> dict[str, bool]:
    return {role: any(s["roles"][role]["order_changed"] for s in ablation_result.values()) for role in ROLES}


# ------------------------------------------------------------------ report
def commit() -> str | None:
    if os.environ.get("GIT_COMMIT"):          # set by ops/evidence/capture.sh: a container has no .git
        return os.environ["GIT_COMMIT"]
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=5).stdout.strip() or None
    except Exception:  # noqa: BLE001
        return None


def run() -> dict[str, Any]:
    logging.getLogger("nrw").setLevel(logging.ERROR)
    policy = load_policy()
    return {"policy_version": policy["policy_version"], "model_version": policy["model_version"], "commit": commit(),
            "tagged_rows": tagged_rows(policy), "holdout": holdout(policy),
            "citizen": citizen_recovery(policy), "ablation": ablation(policy)}


def yes(v: bool) -> str:
    return "yes" if v else "**no**"


def markdown(r: dict[str, Any]) -> str:
    t, h, c, a = r["tagged_rows"], r["holdout"], r["citizen"], r["ablation"]
    out = [f"# Offline validation results\n",
           f"Policy `{r['policy_version']}`, roles `{r['model_version']}`, commit `{r['commit'] or 'unknown'}`. "
           "Produced by `tools/validate_offline.py`; raw output in `validation.json`.\n",
           "## 1. Tagged rows (Temporal role, evaluated at each row's `ts`)\n",
           f"Expected pattern detected on **{t['matched_tag']} of {t['rows_total']}** tagged rows "
           f"({t['matched_doc04']} of {t['rows_total']} against the doc/04 expectations).\n",
           "| Source | DMA | ts | Tag | Expected (tag) | Expected (doc/04) | Detected | Match |",
           "|---|---|---|---|---|---|---|---|"]
    for x in t["rows"]:
        out.append(f"| {x['source']} | {x['dma_id']} | {x['ts']} | {x['tag']} | {', '.join(x['expected_from_tag']) or '-'} "
                   f"| {', '.join(x['expected_doc04']) or '-'} | {', '.join(x['detected']) or 'none'} "
                   f"| {yes(x['match_doc04'])} |")
    out += ["", f"Patterns on the other daily rows (untagged rows up to {t['adjacent_days']} days before a "
                "`physical_leak_onset` tag are counted apart):\n",
            "| Rows | Count | night_flow_uplift | billing_artifact | demand_surge |", "|---|---|---|---|---|"]
    for cls, v in t["other_rows"].items():
        out.append(f"| {cls} | {v['rows']} | {v['night_flow_uplift']} | {v['billing_artifact']} | {v['demand_surge']} |")
    if t["untagged_rows_with_patterns"]:
        out += ["", "Untagged non-generated rows with a pattern:", ""]
        out += [f"- {x['dma_id']} {x['ts']} ({x['class']}, {x['row_origin']}): {', '.join(x['patterns'])}"
                for x in t["untagged_rows_with_patterns"]]
    out += ["", "## 2. Holdout (DAT-04)\n", f"Completed rows accepted: {h['accepted']}, rejected: {h['rejected']}. "
            f"Store: {h['store']}. Data clock after injection: {h['as_of_after']}.\n",
            "| DMA | ts | Night flow | Metered / inflow (from) | RDM-06 | Tag | Expected | Detected | Match | Fused rank / conf |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for x in h["rows"]:
        out.append(f"| {x['dma_id']} | {x['ts']} | {x['night_flow_kl_h']} | {x['metered_consumption_kl']} / "
                   f"{x['inflow_kl']} ({x['completed_from'][:10]}) | {yes(x['rdm06_night_below_hourly_inflow'])} "
                   f"| {x['tag']} | {', '.join(x['expected']) or 'nothing'} | {', '.join(x['detected']) or 'nothing'} "
                   f"| {yes(x['match'])} | #{x['fused_rank']} / {x['fused_confidence']} |")
    out += ["", "## 3. Citizen role with the links and hints hidden\n",
            f"- Explicit `duplicate_of` links recovered: **{c['links_recovered_when_hidden']} of {c['explicit_links']}**",
            f"- `dma_id_hint` values recovered: **{c['hints_recovered_when_hidden']} of {c['hints']}** "
            f"(needs review: {c['hint_results']['needs_review']}, different DMA: {c['hint_results']['different_dma']})",
            f"- Duplicates per rule, links visible: {c['dedup_rule_counts_visible']}; hidden: {c['dedup_rule_counts_hidden']}",
            f"- Reports whose detected language differs from the supplied label: {c['language_label_disagreements']} "
            f"of {c['reports']}"]
    out += [f"- {x['report_id']} (label `{x['supplied_label']}`): detected `{x['detected']}`, expected "
            f"`{x['expected']}` -> {yes(x['detected'] == x['expected'])}" for x in c["language_checks"]]
    every = all_roles_move_order(a)
    out += ["", "## 4. Role ablation (each role's term removed from the priority score)\n",
            f"Every role changes the order in at least one state (AI-01): {yes(all(every.values()))} "
            f"({', '.join(f'{k}: {yes(v)}' for k, v in every.items())}). Removing a term always lowers scores; "
            "whether the order changes depends on the state.\n"]
    for label, s in a.items():
        out += [f"**{label}** (as_of {s['as_of']}): order {' > '.join(s['order'])}; crew slots {', '.join(s['top2'])}.\n",
                "| Role removed | Order changed | DMAs moved | Footrule | New top 2 | Top 2 changed | Max score drop |",
                "|---|---|---|---|---|---|---|"]
        for role, v in s["roles"].items():
            moved = ", ".join(f"{d} {m:+d}" for d, m in v["moved"].items()) or "none"
            out.append(f"| {role} | {'yes' if v['order_changed'] else 'no'} | {moved} | {v['footrule']} | {', '.join(v['top2'])} "
                       f"| {'yes' if v['top2_changed'] else 'no'} | {v['max_score_drop']} |")
        out.append("")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "ops/evidence/validation"), help="output folder")
    ap.add_argument("--strict", action="store_true", help="exit 1 if a tagged or holdout row does not match")
    args = ap.parse_args(argv)
    result = run()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "validation.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str) + "\n",
                                         encoding="utf-8")
    md = markdown(result)
    (out / "validation.md").write_text(md, encoding="utf-8")
    print(md)
    ok = (result["tagged_rows"]["matched_doc04"] == result["tagged_rows"]["rows_total"]
          and all(x["match"] for x in result["holdout"]["rows"]))
    return 0 if ok or not args.strict else 1


if __name__ == "__main__":
    raise SystemExit(main())
