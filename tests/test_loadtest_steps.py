"""M8: per-step load-test statistics (doc/11 s8.1); Locust itself runs only in the loadtest image."""
from __future__ import annotations

import importlib.util

from tests.helpers import ROOT

spec = importlib.util.spec_from_file_location("lt_steps", ROOT / "ops/loadtest/steps.py")
steps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(steps)


def test_percentile_nearest_rank():
    ms = sorted(float(x) for x in range(1, 101))
    assert steps.percentile(ms, 50) == 50 and steps.percentile(ms, 95) == 95 and steps.percentile(ms, 99) == 99
    assert steps.percentile([7.0], 99) == 7.0 and steps.percentile([], 50) is None


def test_requests_counted_in_the_step_they_complete():
    r = steps.StepRecorder([10, 25, 50], 60)
    r.record(5, 1.0, False, 200)                 # before start: ignored
    r.start(100.0)
    for t, ms, failed, status in ((100.5, 4, False, 200), (159.9, 6, False, 200), (160.0, 8, True, 503),
                                  (210.0, 10, False, 200), (230.0, 12, True, "connection_error"), (290.0, 1, False, 200)):
        r.record(t, ms, failed, status)
    s = r.summary()
    assert [x["requests"] for x in s] == [2, 2, 1]                  # 290 s is past the last step
    assert s[1]["errors"] == 1 and s[1]["error_rate"] == 0.5 and s[1]["status_codes"] == {"200": 1, "503": 1}
    assert s[0]["p50_ms"] == 4 and s[0]["p99_ms"] == 6 and s[0]["rps"] == round(2 / 60, 2)
    assert s[2]["status_codes"] == {"connection_error": 1}
    md = steps.markdown(s, {"Commit": "abc1234"})
    assert "| 1 | 10 | 60 s | 2 |" in md and "| Commit | abc1234 |" in md


def test_empty_step_reports_na():
    r = steps.StepRecorder([10], 60)
    r.start(0)
    row = r.summary()[0]
    assert row["requests"] == 0 and row["p95_ms"] is None and row["error_rate"] is None
    assert "n/a" in steps.markdown([row], {})


def test_locustfile_targets_the_queue_and_the_documented_steps():
    src = (ROOT / "ops/loadtest/locustfile.py").read_text(encoding="utf-8")
    assert '"/api/v1/queue"' in src and "between(0.5, 1.5)" in src
    assert '"LOADTEST_STEPS", "10,25,50"' in src and '"LOADTEST_STEP_SECONDS", "60"' in src
