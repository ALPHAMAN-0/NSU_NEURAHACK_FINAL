"""Bangla alert sample (FN-11, EXP-06, doc/07 section 10), rendered from the fusion record only.

Sentence order from CLAUDE.md section 9: area and reports -> night flow -> data-delay caveat ->
confidence level -> safe next step. A sentence is omitted when its field is missing; no number
is invented (NO-09). The area comes from the landmark stored in the report-cluster evidence; a
zone code is never turned into a place name (RDM-01). Marked for native-speaker review (OQ-08).
"""
from __future__ import annotations

from typing import Any

from nrw.common.clock import hours_between, parse_ts

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
BAND_WORD = {"high": "উচ্চ", "medium": "মাঝারি", "low": "নিম্ন"}
NEXT_STEP = {
    "acoustic_survey": "পরবর্তী নিরাপদ পদক্ষেপ হলো শব্দ শনাক্তকারী যন্ত্র দিয়ে পাইপে লিক আছে কি না যাচাই করতে মাঠে দল পাঠানো।",
    "verify": "পরবর্তী নিরাপদ পদক্ষেপ হলো খনন বা অন্য কোনো কাজের আগে মাঠে গিয়ে পরিস্থিতি যাচাই করা।",
    "dma_review": "পরবর্তী নিরাপদ পদক্ষেপ হলো মাঠে দল পাঠানোর আগে এই ডিএমএ-এর মিটার ও বিলিংয়ের তথ্য পর্যালোচনা করা।",
}
COMPLAINT = {
    ("low_pressure",): "পানির চাপ কম থাকার",
    ("no_water",): "পানি না আসার",
}
LABEL = "নমুনা সতর্কবার্তা (অপারেটরদের জন্য)"


def bn(value: Any) -> str:
    return str(value).translate(BN_DIGITS)


def render(record: dict[str, Any]) -> dict[str, Any]:
    sentences: list[str] = []
    cluster = next((p["evidence"] for p in record.get("patterns", []) if p["type"] == "report_cluster"), None)
    if cluster and cluster.get("landmark") and cluster.get("distinct_count"):
        what = COMPLAINT.get(tuple(cluster.get("categories", [])), "পানি সরবরাহ নিয়ে")
        sentences.append(
            f"{cluster['landmark']} এলাকায় গত {bn(cluster['window_h'])} ঘণ্টায় {what} "
            f"{bn(cluster['distinct_count'])}টি আলাদা অভিযোগ এসেছে (মোট বার্তা {bn(cluster['raw_count'])}টি)।")

    t = record.get("roles", {}).get("temporal", {})
    td = t.get("details", {})
    dev = td.get("deviation_pct")
    if t.get("status") == "ok" and not td.get("insufficient_baseline") and dev is not None:
        n = round(abs(dev))
        if n == 0:
            sentences.append(f"{record['dma_id']} এলাকায় রাতে পানির প্রবাহ স্বাভাবিক মাত্রায় আছে।")
        else:
            sentences.append(f"{record['dma_id']} এলাকায় রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে "
                             f"{bn(n)}% {'বেশি' if dev > 0 else 'কম'}।")

    pressure = record.get("freshness", {}).get("pressure", {})
    delayed = False
    if pressure.get("status") in ("stale", "offline") and pressure.get("last_live_at") and record.get("as_of"):
        minutes = round(hours_between(parse_ts(record["as_of"]), parse_ts(pressure["last_live_at"])) * 60)
        sentences.append(f"পানির চাপ মাপার সেন্সর থেকে তথ্য আসতে {bn(minutes)} মিনিট দেরি হচ্ছে।")
        delayed = True

    band = record.get("confidence_band")
    if band in BAND_WORD:
        sentences.append(f"{'তাই ' if delayed else ''}এই মূল্যায়নের ওপর আস্থা {BAND_WORD[band]}।")

    step = record.get("next_step")
    if step in NEXT_STEP:
        sentences.append(NEXT_STEP[step])
    return {"label": LABEL, "text": " ".join(sentences), "sentences": sentences,
            "note": "Template sample; wording to be reviewed by a native Bangla speaker."}
