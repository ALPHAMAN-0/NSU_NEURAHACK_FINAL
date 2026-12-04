#!/usr/bin/env bash
# Evidence capture (doc/11 section 11, doc/09, doc/10): one clean pass through the demo sequence.
#
# Every file under ops/evidence/ except README.md and this script is written by this run. It is
# the raw output of the running stack; nothing is edited by hand.
#
#   ops/evidence/capture.sh --yes                          # compose project "nrw", port 8000
#   NRW_PROJECT=nrwev API_PORT=8010 ops/evidence/capture.sh --yes
#
# It starts with `docker compose down -v` on the chosen compose project (that project's state is
# rebuilt from the Data_Pack), hence --yes. LOADTEST=0 skips the 3-minute load test;
# LOADTEST_MODEL_DOWN=1 adds the optional run with the model service stopped.
set -euo pipefail
[[ "${1:-}" == "--yes" ]] || { echo "usage: $0 --yes   (runs docker compose down -v on project ${NRW_PROJECT:-nrw})" >&2; exit 2; }
cd "$(dirname "$0")/../.."

PROJECT=${NRW_PROJECT:-nrw}
export API_PORT=${API_PORT:-8000}
API="http://127.0.0.1:${API_PORT}"
E=ops/evidence
COMMIT=$(git rev-parse --short HEAD)

dc()   { docker compose -p "$PROJECT" "$@"; }
ctl()  { dc exec -T api nrwctl "$@"; }
get()  { curl -sS "$API$1"; }
pj()   { python3 -m json.tool --no-ensure-ascii; }
save() { get "$1" | pj > "$2"; }
intel() { dc exec -T api python -c "import urllib.request;print(urllib.request.urlopen('http://intelligence:8001$1').read().decode())"; }
step() { echo "== $(date -u +%H:%M:%SZ) $*" | tee -a "$E/run/steps.log"; }
snap() { get /api/v1/queue | python3 -c "import sys,json;print(json.load(sys.stdin)['snapshot_id'])"; }

# until <python condition on q = queue JSON and h = health JSON> <seconds>; prints the seconds waited
until_ok() {
  local cond=$1 limit=$2 t0=$SECONDS
  until python3 - "$API" "$cond" <<'PY' 2>/dev/null
import json, sys, urllib.request
api, cond = sys.argv[1], sys.argv[2]
h = json.load(urllib.request.urlopen(api + "/health", timeout=3))
try:
    q = json.load(urllib.request.urlopen(api + "/api/v1/queue", timeout=3))
except Exception:
    q = {}
sys.exit(0 if eval(cond) else 1)
PY
  do
    (( SECONDS - t0 > limit )) && { echo "timeout after ${limit}s: $cond" >&2; return 1; }
    sleep 1
  done
  echo $(( SECONDS - t0 ))
}
HEALTHY='h["status"] == "ok" and h["components"]["model_service"]["status"] == "up"'

# ui <role> <case_id> key=value ...   (the operator's form post, audit source "ui")
ui() {
  local role=$1 case_id=$2; shift 2
  local args=(); for kv in "$@"; do args+=(--data-urlencode "$kv"); done
  curl -sS -o /dev/null -w "HTTP %{http_code} -> %{redirect_url}\n" -b "nrw_role=$role" \
       -X POST "$API/ui/cases/$case_id/transition" "${args[@]}"
}

summary() {  # one line per DMA from a saved queue JSON
  python3 - "$1" <<'PY'
import json, sys
q = json.load(open(sys.argv[1]))
print(f'as_of {q["as_of"]}  snapshot {q["snapshot_id"]}  epoch {q["epoch"]}  ranker {q["ranker"]}  '
      f'fallback_banner {"yes" if q.get("fallback_banner") else "no"}')
for i in q["items"]:
    fr = i["frozen"]
    print(f'#{i["rank"]} {i["dma_id"]} score={i["priority_score"]} conf={i["confidence"]} band={i["confidence_band"]} '
          f'review={i["review_required"]} next={i["next_step"]} degraded={i["degraded"]} '
          f'frozen={fr["frozen_at"] if fr["is_frozen"] else "-"} patterns={[p["type"] for p in i["patterns"]]} '
          f'conflicts={i["conflicts"]} gaps={i["gaps"]} crew_slot={(i["crew"] or {}).get("slot")}')
PY
}

rm -rf "$E"/{run,health,metrics,ingest,scenarios,cases,resilience,flows,audit,logs,loadtest,validation}
mkdir -p "$E"/{run,health,metrics,ingest,scenarios,cases,resilience,flows,audit,logs,loadtest,validation}

# ------------------------------------------------------------------ 0. context
{
  echo "Captured (UTC): $(date -u +%FT%TZ)"
  echo "Commit: $COMMIT (files with uncommitted changes: $(git status --porcelain | grep -vc '^??' || true))"
  echo "Compose project: $PROJECT, API port: $API_PORT (bound to 127.0.0.1)"
  echo "Host OS: $(uname -srm)"
  if [[ "$(uname -s)" == Darwin ]]; then
    echo "Host CPU: $(sysctl -n machdep.cpu.brand_string), $(sysctl -n hw.ncpu) cores"
    echo "Host memory: $(( $(sysctl -n hw.memsize) / 1024 / 1024 / 1024 )) GiB"
    echo "macOS: $(sw_vers -productVersion)"
  else
    echo "Host CPU: $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | xargs), $(nproc) cores"
    echo "Host memory: $(awk '/MemTotal/ {printf "%.1f GiB", $2/1024/1024}' /proc/meminfo)"
  fi
  echo "Docker engine: $(docker info --format '{{.ServerVersion}}, {{.NCPU}} CPUs, {{.MemTotal}} bytes for containers')"
  echo "Docker Compose: $(docker compose version --short)"
} > "$E/run/context.txt"
HOST_SPEC="$(grep -E '^Host (CPU|memory)|^Docker engine' "$E/run/context.txt" | cut -d: -f2- | xargs | tr '\n' ';')"
cat "$E/run/context.txt"

# ------------------------------------------------------------------ 1. clean start (OPS-01, OPS-03)
step "clean start: down -v, up --build"
dc down -v --remove-orphans > "$E/run/01-down.txt" 2>&1
t0=$SECONDS
dc up --build -d > "$E/run/02-up.txt" 2>&1
up_s=$(( SECONDS - t0 ))
healthy_s=$(until_ok "$HEALTHY" 180)
echo "docker compose up --build -d returned after ${up_s}s; /health ok with the model service up ${healthy_s}s later" \
  | tee "$E/run/03-time-to-healthy.txt"
dc ps > "$E/run/04-compose-ps.txt"

# ------------------------------------------------------------------ 2. health, version, metrics (OPS-04)
step "baseline health, version, metrics"
save /health "$E/health/api-baseline.json"
intel /health | pj > "$E/health/intelligence-baseline.json"
save /api/v1/version "$E/health/version.json"
save /api/v1/queue "$E/scenarios/00-queue-baseline.json"
summary "$E/scenarios/00-queue-baseline.json" > "$E/scenarios/00-queue-baseline.txt"
get /metrics > "$E/metrics/api-baseline.txt"
intel /metrics > "$E/metrics/intelligence-baseline.txt"

# ------------------------------------------------------------------ 3. invalid ingest (DAT-03, RES-02)
step "invalid ingest"
ctl ingest dma_metrics /data_pack/samples/invalid_ingest.csv > "$E/ingest/01-invalid-ingest-response.json" 2>&1
save "/api/v1/ingest/rejections?limit=6" "$E/ingest/02-rejections.json"
get /ingest > "$E/ingest/03-ingest-page.html"

# ------------------------------------------------------------------ 4. Scenario B alone (doc/09 s3.4)
step "scenario B on a fresh baseline"
ctl reset-baseline > "$E/scenarios/b-00-reset.txt" 2>&1
ctl replay b > "$E/scenarios/b-01-replay.txt" 2>&1
save /api/v1/queue "$E/scenarios/b-02-queue.json"
summary "$E/scenarios/b-02-queue.json" > "$E/scenarios/b-02-queue.txt"
save /api/v1/queue/DMA-DHN-003 "$E/scenarios/b-03-dhn-003-record.json"
get /dma/DMA-DHN-003 > "$E/scenarios/b-04-dhn-003-card.html"
ctl replay b > "$E/scenarios/b-05-replay-again.txt" 2>&1

# ------------------------------------------------------------------ 5. Scenario C alone (doc/09 s4.4)
step "scenario C on a fresh baseline"
ctl reset-baseline > "$E/scenarios/c-00-reset.txt" 2>&1
ctl replay c > "$E/scenarios/c-01-replay.txt" 2>&1
save /api/v1/queue "$E/scenarios/c-02-queue.json"
summary "$E/scenarios/c-02-queue.json" > "$E/scenarios/c-02-queue.txt"
save /api/v1/queue/DMA-GUL-014 "$E/scenarios/c-03-gul-014-record.json"
save /api/v1/queue/DMA-MDP-007 "$E/scenarios/c-04-mdp-007-record.json"
get /dma/DMA-GUL-014 > "$E/scenarios/c-05-gul-014-card.html"
save /health "$E/health/api-after-c.json"
get /ui/partials/status > "$E/scenarios/c-06-status-strip.html"

# ------------------------------------------------------------------ 6. B and C on one baseline, both orders (doc/09 s5)
step "B and C together, both orders"
ctl reset-baseline > /dev/null 2>&1
ctl replay c > "$E/scenarios/bc-01-c.txt" 2>&1
ctl replay b > "$E/scenarios/bc-02-then-b.txt" 2>&1
save /api/v1/queue "$E/scenarios/bc-03-queue-c-then-b.json"
ctl reset-baseline > "$E/scenarios/bc-04-reset.txt" 2>&1
ctl replay b > "$E/scenarios/bc-05-b.txt" 2>&1
ctl replay c > "$E/scenarios/bc-06-then-c.txt" 2>&1
save /api/v1/queue "$E/scenarios/bc-07-queue-b-then-c.json"
summary "$E/scenarios/bc-07-queue-b-then-c.json" > "$E/scenarios/bc-07-queue-b-then-c.txt"
python3 - "$E/scenarios" <<'PY'
import json, sys
d = sys.argv[1]
def per_dma(name):
    q = json.load(open(f"{d}/{name}"))
    return {i["dma_id"]: {"rank": i["rank"], "priority_score": i["priority_score"], "confidence": i["confidence"],
                          "review_required": i["review_required"], "degraded": i["degraded"],
                          "frozen": i["frozen"]["is_frozen"], "frozen_at": i["frozen"]["frozen_at"],
                          "conflicts": i["conflicts"]} for i in q["items"]}
a, b = per_dma("bc-03-queue-c-then-b.json"), per_dma("bc-07-queue-b-then-c.json")
json.dump({"equal_per_dma": a == b, "c_then_b": a, "b_then_c": b}, open(f"{d}/bc-08-order-comparison.json", "w"), indent=2)
print("B then C equals C then B per DMA:", a == b)
PY
{ ctl replay b; ctl replay c; } > "$E/scenarios/bc-09-replay-both-again.txt" 2>&1

# ------------------------------------------------------------------ 7. case flow on the B+C state (doc/06, CASE-03, USR-03)
step "case flow through the UI forms"
SNAP=$(snap)
save /api/v1/cases/CASE-WO-8831 "$E/cases/01-case-before.json"
{
  echo "# 1. Coordinator assigns CASE-WO-8831 to CREW-N1 without a review note (the item needs human review)"
  ui coordinator CASE-WO-8831 action=assign assign_to=crew:CREW-N1 "snapshot_id=$SNAP"
  echo "# 2. Coordinator assigns with a review note"
  ui coordinator CASE-WO-8831 action=assign assign_to=crew:CREW-N1 "snapshot_id=$SNAP" \
     "review_note=Pressure feed stale since 14:32 UTC; acoustic check before any excavation"
  echo "# 3. Analyst tries to acknowledge (not an analyst action)"
  ui analyst CASE-WO-8831 action=acknowledge
  echo "# 4. Crew lead acknowledges"
  ui crew_lead CASE-WO-8831 action=acknowledge
} > "$E/cases/02-ui-transitions.txt"
save /api/v1/cases/CASE-WO-8831 "$E/cases/03-case-after.json"
save /api/v1/cases/CASE-WO-8831/events "$E/cases/04-case-events.json"
get /cases/CASE-WO-8831 > "$E/cases/05-case-page.html"
get / > "$E/cases/06-queue-page.html"

# ------------------------------------------------------------------ 8. resilience (doc/10): RES-01 and RES-05
step "RES-01: stop the model service"
dc stop intelligence > "$E/resilience/01-stop.txt" 2>&1
s=$(until_ok 'q.get("ranker") == "fallback"' 60)
echo "fallback ranker serving ${s}s after docker compose stop intelligence" > "$E/resilience/02-time-to-fallback.txt"
save /health "$E/resilience/03-health-model-down.json"
save /api/v1/queue "$E/resilience/04-queue-fallback.json"
summary "$E/resilience/04-queue-fallback.json" > "$E/resilience/04-queue-fallback.txt"
get / > "$E/resilience/05-queue-page-fallback.html"
get /metrics > "$E/metrics/api-model-down.txt"
step "RES-01: start the model service"
dc start intelligence > "$E/resilience/06-start.txt" 2>&1
s=$(until_ok 'q.get("ranker") == "fusion" and '"$HEALTHY" 90)
echo "fusion ranker back ${s}s after docker compose start intelligence" > "$E/resilience/07-time-to-recovery.txt"
save /health "$E/resilience/08-health-recovered.json"
dc logs --no-color --no-log-prefix intelligence > "$E/logs/intelligence-1.jsonl" 2>&1
step "RES-05: one role down (DISABLED_ROLES=citizen)"
DISABLED_ROLES=citizen dc up -d intelligence > "$E/resilience/09-disable-citizen.txt" 2>&1
s=$(until_ok '"citizen" in q["items"][0]["gaps"]' 90)
echo "citizen role reported unavailable and fused around ${s}s after the restart" > "$E/resilience/10-time-to-role-gap.txt"
save /health "$E/resilience/11-health-role-down.json"
intel /health | pj > "$E/resilience/12-intelligence-health-role-down.json"
save /api/v1/queue "$E/resilience/13-queue-role-down.json"
summary "$E/resilience/13-queue-role-down.json" > "$E/resilience/13-queue-role-down.txt"
dc logs --no-color --no-log-prefix intelligence > "$E/logs/intelligence-2-citizen-disabled.jsonl" 2>&1
DISABLED_ROLES= dc up -d intelligence > "$E/resilience/14-restore-roles.txt" 2>&1
s=$(until_ok '"citizen" not in q["items"][0]["gaps"] and '"$HEALTHY" 90)
echo "all four roles back ${s}s after the restart" > "$E/resilience/15-time-to-roles-restored.txt"

# ------------------------------------------------------------------ 9. flow 2 recover: c-restore (doc/09 s4.5, s10)
step "flow 2: c-restore"
ctl replay c-restore > "$E/flows/2-01-replay-c-restore.txt" 2>&1
save /api/v1/queue "$E/flows/2-02-queue-after-restore.json"
summary "$E/flows/2-02-queue-after-restore.json" > "$E/flows/2-02-queue-after-restore.txt"
save /health "$E/flows/2-03-health-after-restore.json"

# ------------------------------------------------------------------ 10. flow 1: detect -> ... -> Scenario E closure (doc/09 s6, s10)
step "flow 1: case closure with Scenario E"
ctl reset-baseline > "$E/flows/1-00-reset.txt" 2>&1
save /api/v1/queue "$E/flows/1-01-queue-baseline.json"
SNAP=$(snap)
{
  echo "# Coordinator assigns CASE-WO-8831 to CREW-N1"
  ui coordinator CASE-WO-8831 action=assign assign_to=crew:CREW-N1 "snapshot_id=$SNAP" "review_note=Night-flow uplift and open WO; acoustic survey first"
  echo "# Crew lead acknowledges"
  ui crew_lead CASE-WO-8831 action=acknowledge
} > "$E/flows/1-02-ui-transitions.txt"
ctl replay e > "$E/flows/1-03-replay-e.txt" 2>&1
ctl replay e > "$E/flows/1-04-replay-e-again.txt" 2>&1
save /api/v1/cases/CASE-WO-8831 "$E/flows/1-05-case-closed.json"
save /api/v1/cases/CASE-WO-8831/events "$E/flows/1-06-case-events.json"
save /api/v1/queue "$E/flows/1-07-queue-after-e.json"
summary "$E/flows/1-07-queue-after-e.json" > "$E/flows/1-07-queue-after-e.txt"
get /cases/CASE-WO-8831 > "$E/flows/1-08-case-page.html"

# ------------------------------------------------------------------ 11. Scenarios A and D (doc/09 s7, s8)
step "scenario A on a fresh baseline"
ctl reset-baseline > /dev/null 2>&1
ctl replay a > "$E/scenarios/a-01-replay.txt" 2>&1
save /api/v1/queue/DMA-JTR-002 "$E/scenarios/a-02-jtr-002-record.json"
save /api/v1/queue "$E/scenarios/a-03-queue.json"
summary "$E/scenarios/a-03-queue.json" > "$E/scenarios/a-03-queue.txt"
step "scenario D on a fresh baseline"
ctl reset-baseline > /dev/null 2>&1
ctl replay d > "$E/scenarios/d-01-replay.txt" 2>&1
save /api/v1/queue/DMA-MDP-007 "$E/scenarios/d-02-mdp-007-record.json"
save /api/v1/queue "$E/scenarios/d-03-queue.json"
summary "$E/scenarios/d-03-queue.json" > "$E/scenarios/d-03-queue.txt"

# ------------------------------------------------------------------ 12. audit across epochs (ADR 0015, DLV-13)
step "audit export across all epochs"
ctl export-audit --epoch all > "$E/audit/audit-all-epochs.csv"
get /metrics > "$E/metrics/api-end.txt"
intel /metrics > "$E/metrics/intelligence-end.txt"

# ------------------------------------------------------------------ 13. load test (OPS-06, ADR 0012)
if [[ "${LOADTEST:-1}" != 0 ]]; then
  step "load test: baseline + B + C, 10/25/50 users x 60 s"
  ctl reset-baseline > /dev/null 2>&1; ctl replay b > /dev/null 2>&1; ctl replay c > /dev/null 2>&1
  GIT_COMMIT=$COMMIT HOST_SPEC="$HOST_SPEC" dc --profile loadtest run --rm loadtest > "$E/loadtest/locust-stdout.txt" 2>&1
  if [[ "${LOADTEST_MODEL_DOWN:-0}" == 1 ]]; then
    step "optional load test with the model service stopped"
    dc stop intelligence > /dev/null 2>&1
    until_ok 'q.get("ranker") == "fallback"' 60 > /dev/null
    mkdir -p "$E/loadtest/model-down"
    GIT_COMMIT=$COMMIT HOST_SPEC="$HOST_SPEC" dc --profile loadtest run --rm -e LOADTEST_OUT=ops/evidence/loadtest/model-down \
      loadtest locust -f ops/loadtest/locustfile.py --headless --host http://api:8000 \
      --csv ops/evidence/loadtest/model-down/queue --html ops/evidence/loadtest/model-down/queue.html --only-summary \
      > "$E/loadtest/model-down/locust-stdout.txt" 2>&1
    dc start intelligence > /dev/null 2>&1
    until_ok "$HEALTHY"' and q.get("ranker") == "fusion"' 90 > /dev/null
  fi
fi

# ------------------------------------------------------------------ 14. offline validation harness (AI-08)
step "offline validation harness"
dc run --rm --no-deps --user root -e GIT_COMMIT="$COMMIT" -v "$PWD/$E:/app/$E" api \
  python tools/validate_offline.py --out "$E/validation" > "$E/validation/stdout.txt" 2>&1

# ------------------------------------------------------------------ 15. logs (OPS-05, DLV-07)
step "logs"
dc logs --no-color --no-log-prefix api > "$E/logs/api.jsonl" 2>&1
dc logs --no-color --no-log-prefix intelligence > "$E/logs/intelligence-3.jsonl" 2>&1
python3 - "$E/logs" <<'PY'
import json, sys
from pathlib import Path
d = Path(sys.argv[1])
lines = []
for f in sorted(d.glob("*.jsonl")):
    for raw in f.read_text(encoding="utf-8").splitlines():
        try:
            lines.append(json.loads(raw))
        except ValueError:
            pass
counts = {}
for x in lines:
    counts[(x.get("event"), x.get("level"))] = counts.get((x.get("event"), x.get("level")), 0) + 1
(d / "event-counts.txt").write_text("".join(f"{n:6d}  {lvl:<8} {ev}\n" for (ev, lvl), n in sorted(counts.items())))
groups = {"ingest-rejections": ("ingest.reject", "ingest.failed"),
          "fusion": ("fusion.run", "fusion.decision", "freeze.applied", "freeze.released", "clock.advanced"),
          "fallback-and-health": ("health.change", "fallback.engaged", "fallback.cleared", "role.unavailable"),
          "cases-and-audit": ("case.transition", "signal.review", "audit.duplicate_suppressed"),
          "replay-and-reset": ("replay.applied", "replay.failed", "baseline.reset")}
ex = d / "excerpts"
ex.mkdir(exist_ok=True)
for name, events in groups.items():
    pick = [x for x in lines if x.get("event") in events]
    (ex / f"{name}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in pick), encoding="utf-8")
print(f"{len(lines)} log lines, {len(counts)} event/level pairs")
PY
step "done"
