"""M1: contracts, versions, health, error envelope and the PII filter."""
import io
import json
import logging

from fastapi.testclient import TestClient

from nrw.common import logs
from nrw.common.logs import log_event
from nrw.common.policy import load_policy, versions
from nrw.contracts.fusion_record import FusionRecord

FIXTURE = __import__("pathlib").Path(__file__).parent / "fixtures" / "fusion_record.json"


def test_versions_come_from_policy_file():
    policy = load_policy()
    assert versions()["policy_version"] == policy["policy_version"] == "policy-0.1.0"
    assert versions()["model_version"] == policy["model_version"] == "roles-0.1.0"


def test_fixture_fusion_record_matches_contract():
    record = FusionRecord.model_validate(json.loads(FIXTURE.read_text()))
    assert record.review_required is True and record.confidence <= 0.9


def test_intelligence_rejects_ground_truth_tag():
    from nrw.intelligence.app import app
    client = TestClient(app)
    body = {"as_of": "2025-12-01T16:14:00Z", "shared": {"dma_master": []}, "dmas": [], "ground_truth_tag": "MARKER-GT-VALUE"}
    resp = client.post("/v1/score", json=body)
    assert resp.status_code == 422
    assert resp.json()["error"]["details"][0]["field"] == "ground_truth_tag"
    assert "MARKER-GT-VALUE" not in resp.text


def test_pii_filter_drops_text_and_masks_phone_and_email():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logs.add_handler(handler)
    try:
        log_event("test", "signal.review", text="MARKER-TEXT", note="secret note",
                  reason="call 01712345678 or a@b.com", lat=23.7)
    finally:
        logging.getLogger("nrw").removeHandler(handler)
    line = stream.getvalue()
    assert "MARKER-TEXT" not in line and "secret note" not in line
    assert "01712345678" not in line and "a@b.com" not in line and "23.7" not in line
    assert "[phone]" in line and "[email]" in line
