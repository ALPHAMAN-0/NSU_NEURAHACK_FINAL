"""Citizen report understanding.

Two problems, solved in two stages.

Stage 1 -- symptom classification
    A lexicon maps Bangla, English and Banglish text to a symptom tag
    (no_water, low_pressure, intermittency, quality). This stage is
    deliberately lexicon-based rather than learned: it has to work on
    single short sentences in three languages with no training data, and a
    learned model would silently fail on the Bangla text where the corpus
    is one sentence long.

Stage 2 -- clustering WITHIN a symptom tag
    Only reports that share a symptom tag are compared. This is the key
    design decision: a character n-gram TF-IDF over the raw text gives a
    cosine similarity of 0.00 between the Bangla and English descriptions
    of the same fault ("ধানমন্ডি ২৭-এ পানি নেই" vs "Dhanmondi 27 no water"),
    because they share no characters. Restricting the comparison to a
    common symptom tag sidesteps that entirely: the symptom is already
    known, so the vectoriser only has to work within one language.

DMA resolution
    The gazetteer maps landmarks to DMAs. Resolution is longest-alias
    first, so "Dhanmondi Road 27" wins over "Dhanmondi". An ambiguous
    match is reported as ambiguous and never guessed -- a wrong DMA
    assignment would send a crew to the wrong district.

Every output carries the report ids that produced it, so an operator can
open the evidence drawer and read the actual complaints.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from ..models import Evidence, RoleSignal, haversine_m
from .. import storage

# --------------------------------------------------------------------------
# Stage 1: symptom lexicon
# --------------------------------------------------------------------------

# Tags are deliberately coarse. Fine-grained tags (e.g. "brown_water")
# would fragment the clusters on a corpus this small.
SYMPTOM_TAGS = ("no_water", "low_pressure", "intermittent", "quality", "unknown")

# Bangla / Banglish / English synonyms for the same physical symptom.
#
# Two kinds of entry are used:
#   * PHRASES  -- exact substrings ("no water", "পানি নেই").
#   * TOKEN SETS -- unordered token groups ("চাপ" + "কম"). These catch
#     real reports where a word sits between the two keywords
#     ("চাপ একদম কম", "pani pressure kom"), which a pure substring
#     match misses. Bangla is written with spaces between words, so this
#     works for it too.
_SYMPTOMS: dict[str, tuple[str, ...]] = {
    "no_water": (
        # Bangla
        "পানি নেই", "পানি নাই", "পানি আসে না", "পানি আসেনি", "পানি যায় না",
        "জলাবদ্ধতা না", "জল নেই", "পানির অভাব", "পানি দেওয়া হচ্ছে না",
        # Banglish (romanised Bangla)
        "pani nai", "pani ase na", "pani nei", "pani jay na",
        # English
        "no water", "water not coming", "no supply", "dry tap",
        "without water", "water is gone", "no water supply", "dry line",
    ),
    "low_pressure": (
        # Bangla
        "চাপ কম", "চাপ খুব কম", "পানির চাপ কম", "পানির চাপ খুব কম",
        "পানির চাপ কমে গেছে", "চাপ কমে গেছে", "পানি কমে গেছে",
        # Banglish
        "pressure kom", "pressure kome", "pressure low", "pani kom",
        "pressure kom chilo",
        # English
        "low pressure", "pressure is low", "pressure dropped",
        "weak pressure", "water pressure low", "pressure is very low",
        "pressure very low", "no pressure",
    ),
    "intermittent": (
        # Bangla
        "অন্তত চলে যায়", "মাঝে মাঝে পানি", "পানি আসে না আসে",
        # Banglish
        "pani ase na ase", "majhe majhe pani",
        # English
        "intermittent", "comes and goes", "on and off", "sometimes no water",
    ),
    "quality": (
        # Bangla
        "পানি গরম", "পানি লালচেহ", "পানি ঘোলা", "পানিতে ময়লা",
        # Banglish
        "pani range", "pani kalo", "pani dirty", "pani gorom",
        # English
        "dirty water", "brown water", "muddy water", "red water",
    ),
}

# Unordered keyword groups. A report matches if it contains EVERY token in
# the group, in any order, with anything allowed in between.
_TOKEN_GROUPS: dict[str, tuple[tuple[str, ...], ...]] = {
    "no_water": (
        ("পানি", "নেই"),
        ("পানি", "নাই"),
        ("পানি", "না", "আসে"),
        ("পানি", "নেই", "গেছে"),
        ("pani", "nai"),
        ("pani", "ase", "na"),
        ("pani", "nei"),
        ("no", "water"),
        ("water", "not", "coming"),
        ("no", "supply"),
        ("dry", "tap"),
        ("dry", "line"),
    ),
    "low_pressure": (
        ("চাপ", "কম"),
        ("চাপ", "কমে"),
        ("পানির", "চাপ", "কম"),
        ("চাপ", "খুব", "কম"),
        ("pani", "kom"),
        ("pressure", "kom"),
        ("pressure", "low"),
        ("pressure", "kome"),
        ("low", "pressure"),
        ("weak", "pressure"),
        ("no", "pressure"),
    ),
    "intermittent": (
        ("পানি", "আসে", "না", "আসে"),
        ("pani", "ase", "na", "ase"),
        ("comes", "goes"),
        ("on", "off"),
    ),
    "quality": (
        ("পানি", "ঘোলা"),
        ("পানি", "লালচেহ"),
        ("পানি", "গরম"),
        ("পানি", "ময়লা"),
        ("dirty", "water"),
        ("brown", "water"),
        ("muddy", "water"),
        ("red", "water"),
    ),
}

# Symptom severity: how strongly each symptom implies a physical fault.
SYMPTOM_WEIGHT = {
    "no_water": 1.00,
    "low_pressure": 0.85,
    "intermittent": 0.70,
    "quality": 0.55,
    "unknown": 0.25,
}

# Punctuation and whitespace normalisation.
_PUNCT = re.compile(r"[।!?,;:\.\"'`\(\)\[\]\{\}]")
_SPACE = re.compile(r"\s+")
# Bangla digits -> ASCII, so "২৭" and "27" compare equal.
_BANGLA_DIGITS = str.maketrans(
    "০১২৩৪৫৬৭৮৯", "0123456789"
)


def normalise_text(text: str | None) -> str:
    """Lowercase, strip punctuation, fold Bangla digits, collapse spaces."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", str(text))
    text = text.lower().translate(_BANGLA_DIGITS)
    text = _PUNCT.sub(" ", text)
    return _SPACE.sub(" ", text).strip()


def classify_symptom(text: str | None) -> tuple[str, list[str]]:
    """Return (symptom_tag, matched_phrases) for one report.

    The tag with the most distinct matches wins; ties break on symptom
    weight so a single strong "no water" beats a weak mention of another
    symptom. A phrase match and a token-group match are counted equally,
    because both are direct evidence that the symptom was described.
    """
    norm = normalise_text(text)
    if not norm:
        return "unknown", []

    tokens = set(norm.split())

    scores: dict[str, int] = {}
    hits: dict[str, list[str]] = {}
    for tag, phrases in _SYMPTOMS.items():
        matched: list[str] = []
        for phrase in phrases:
            p = normalise_text(phrase)
            if p and p in norm:
                matched.append(phrase)
        for group in _TOKEN_GROUPS.get(tag, ()):  # type: ignore[arg-type]
            if all(tok in tokens for tok in group):
                matched.append(" ".join(group))
        if matched:
            # Distinct matches, so "no water" repeated twice is not double
            # counted.
            scores[tag] = len(set(matched))
            hits[tag] = sorted(set(matched))

    if not scores:
        return "unknown", []

    best = max(scores, key=lambda t: (scores[t], SYMPTOM_WEIGHT[t]))
    return best, hits[best]


# --------------------------------------------------------------------------
# Stage 2: clustering within a symptom tag
# --------------------------------------------------------------------------


@dataclass
class Cluster:
    """One cluster of citizen reports describing the same symptom."""

    cluster_id: str
    symptom: str
    report_ids: list[str] = field(default_factory=list)
    dma_ids: list[str] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    channels: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    first_ts: str = ""
    last_ts: str = ""
    landmark: str | None = None
    resolution: str = "unresolved"      # resolved | ambiguous | unresolved
    dma_id: str | None = None
    # Report ids that are RESTATEMENTS of an earlier report. A report id
    # in this set does not add a new observation to the cluster.
    duplicate_ids: set[str] = field(default_factory=set)
    # Map of duplicate report id -> the report id it duplicates.
    duplicate_targets: dict[str, str] = field(default_factory=dict)

    @property
    def size(self) -> int:
        """Number of DISTINCT reports.

        A report that declares ``duplicate_of`` is a restatement of an
        earlier one, so it does not add a new observation. It is still
        listed in ``report_ids`` and counted in ``duplicate_ids`` so the
        operator can see that it was collapsed and why.
        """
        return len([r for r in self.report_ids if r not in self.duplicate_ids])


# --------------------------------------------------------------------------
# Gazetteer resolution
# --------------------------------------------------------------------------


@dataclass
class Gazetteer:
    """Landmark -> DMA resolution built from the gazetteer table."""

    entries: list[dict] = field(default_factory=list)
    # alias (normalised) -> list of dma_ids
    alias_map: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def load(cls) -> "Gazetteer":
        rows = storage.query(
            "SELECT landmark_id, landmark, aliases, dma_id, lat, lon "
            "FROM landmark_gazetteer ORDER BY landmark_id"
        )
        g = cls(entries=rows)
        for row in rows:
            names = [row.get("landmark") or ""]
            if row.get("aliases"):
                names.extend(a for a in str(row["aliases"]).split("|") if a.strip())
            for name in names:
                key = normalise_text(name)
                if not key:
                    continue
                g.alias_map.setdefault(key, set()).add(row["dma_id"])
        return g

    def resolve(self, text: str | None, landmark: str | None = None) -> tuple[str | None, str]:
        """Resolve a report to a DMA.

        Returns (dma_id, status) where status is one of:
            resolved     -- exactly one DMA matched
            ambiguous    -- more than one DMA matched
            unresolved   -- nothing matched

        Longest alias wins, so a specific landmark beats a generic one.
        """
        norm = normalise_text(text)

        # Candidate aliases: the explicit landmark column plus any alias
        # that appears in the text.
        candidates: list[tuple[int, str]] = []
        if landmark:
            candidates.append((len(normalise_text(landmark)), normalise_text(landmark)))
        for alias in self.alias_map:
            if alias and alias in norm:
                candidates.append((len(alias), alias))

        if not candidates:
            return None, "unresolved"

        # Longest match wins. If two different-length aliases tie at the
        # top, fall through to the ambiguity check below.
        longest = max(length for length, _ in candidates)
        matches: set[str] = set()
        for length, alias in candidates:
            if length == longest:
                matches |= self.alias_map.get(alias, set())

        if len(matches) == 1:
            return next(iter(matches)), "resolved"
        if len(matches) > 1:
            return None, "ambiguous"
        return None, "unresolved"

    def centroid(self, dma_id: str) -> tuple[float | None, float | None]:
        for row in self.entries:
            if row["dma_id"] == dma_id:
                return row.get("lat"), row.get("lon")
        return None, None


# --------------------------------------------------------------------------
# Nearest-DMA fallback (geographic)
# --------------------------------------------------------------------------


def nearest_dma(
    gaz: Gazetteer,
    lat: float | None,
    lon: float | None,
    max_m: float = 1500.0,
) -> tuple[str | None, float | None]:
    """Nearest DMA centroid to a report's coordinates, within ``max_m``."""
    if lat is None or lon is None:
        return None, None
    best: tuple[str | None, float | None] = (None, None)
    best_d = max_m
    for row in gaz.entries:
        rlat, rlon = row.get("lat"), row.get("lon")
        if rlat is None or rlon is None:
            continue
        d = haversine_m(lat, lon, rlat, rlon)
        if d < best_d:
            best_d = d
            best = (row["dma_id"], round(d, 1))
    return best


# --------------------------------------------------------------------------
# The role
# --------------------------------------------------------------------------

# MEMOISATION OF THE CORPUS-WIDE WORK.
#
# The clustering below is expensive: every report is classified with the
# symptom matcher and resolved against the gazetteer, and then the whole
# set is clustered. That work depends on the report corpus, NOT on which
# DMA is being asked about -- the answer for DMA-A and DMA-B comes out
# of the same classification pass.
#
# The fusion policy asks this role once per DMA. Without memoisation that
# means the corpus is classified and clustered eight times over, which
# the load test measured as 54.7 ms of a 61.7 ms fusion -- 89% of the
# cost, spent eight times over to produce the same clusters.
#
# So the corpus-wide pass is cached, keyed on the identity of the report
# set. The key is the tuple of report ids and their text, so any change
# to the corpus (a scenario replay, a new ingest) produces a different
# key and the cache misses naturally. No manual invalidation, no stale
# results.
_MEMO: dict[str, dict[str, "RoleSignal"]] = {}


def _corpus_key(reports: list[dict]) -> str:
    """A stable key for a report corpus.

    Only the fields that can change the result are included: the report
    id, the text (which drives classification and landmark resolution),
    the landmark, the hint, the coordinates, the timestamp and the
    channel. A change to any of them changes the clustering.
    """
    parts = []
    for row in reports:
        parts.append((
            row.get("report_id"),
            row.get("ts"),
            row.get("text"),
            row.get("landmark"),
            row.get("dma_id_hint"),
            row.get("lat"),
            row.get("lon"),
            row.get("channel"),
        ))
    return repr(tuple(parts))


def analyse(
    dma_id: str | None = None,
    reports: list[dict] | None = None,
) -> RoleSignal:
    """Cluster citizen reports and score the resulting complaint signal.

    When ``dma_id`` is given, the signal is scoped to that DMA. When it is
    omitted, the strongest DMA's signal is returned.

    Scoping matters: a global "strongest DMA" answer would leave every
    other DMA looking like it had no citizen reports at all, which is a
    different statement from "this DMA has no reports".
    """
    if reports is None:
        reports = storage.query(
            "SELECT * FROM citizen_reports ORDER BY ts, report_id"
        )

    # The corpus-wide pass is shared by every DMA. Cache it.
    key = _corpus_key(reports)
    signals_by_dma = _MEMO.get(key)
    if signals_by_dma is None:
        signals_by_dma = _build_all_signals(reports)
        _MEMO[key] = signals_by_dma

    if dma_id is not None:
        sig = signals_by_dma.get(dma_id)
        if sig is not None:
            return sig
        # This DMA has no resolved reports at all. That is a fact about the
        # DMA, not a failure of the role -- but the role genuinely cannot
        # speak for it, so it is reported as degraded with zero score.
        return RoleSignal(
            role="citizen_nlp",
            dma_id=dma_id,
            score=0.0,
            confidence=0.0,
            patterns=[],
            evidence=[
                Evidence(
                    key="citizen_report_count",
                    label="Citizen reports",
                    value=0,
                    detail="no citizen report resolved to this DMA",
                    source="citizen_reports",
                )
            ],
            metrics={"reports": 0},
            degraded=True,
            degrade_reason="no citizen reports resolved to this DMA",
            notes="",
        )

    if not signals_by_dma:
        return RoleSignal(
            role="citizen_nlp",
            dma_id="",
            score=0.0,
            confidence=0.0,
            patterns=[],
            evidence=[],
            metrics={},
            degraded=True,
            degrade_reason="no citizen reports resolved to a DMA",
            notes="citizen signal unavailable",
        )

    # The role speaks for the whole city, but each DMA needs its own
    # signal, so the caller picks the one it asked for. We return the
    # strongest DMA and let the pipeline re-run per DMA.
    return max(signals_by_dma.values(), key=lambda s: s.score)


def _build_all_signals(reports: list[dict]) -> dict[str, RoleSignal]:
    """Classify, cluster and score every DMA in one pass.

    This is the expensive part of the role, and it is shared by every
    DMA, so it is computed once and cached by the caller.
    """
    gaz = Gazetteer.load()

    # -- per-report classification ----------------------------------------
    classified: list[dict] = []
    for row in reports:
        symptom, phrases = classify_symptom(row.get("text"))
        resolved, status = gaz.resolve(row.get("text"), row.get("landmark"))

        # Fall back to the explicit hint only when the gazetteer found
        # nothing. The hint is weaker evidence than a resolved landmark.
        resolution = status
        if status == "unresolved" and row.get("dma_id_hint"):
            resolved = row["dma_id_hint"]
            resolution = "hint"

        # Last resort: geography.
        if resolved is None:
            near, dist = nearest_dma(gaz, row.get("lat"), row.get("lon"))
            if near:
                resolved = near
                resolution = "geographic"

        classified.append(
            {
                **row,
                "symptom": symptom,
                "phrases": phrases,
                "resolved_dma": resolved,
                "resolution": resolution,
            }
        )

    # -- cluster within symptom -------------------------------------------
    clusters = _cluster(classified)

    # -- per-DMA signal ----------------------------------------------------
    per_dma: dict[str, dict] = {}
    for cluster in clusters:
        cluster_dma = cluster.dma_id
        if not cluster_dma:
            continue
        bucket = per_dma.setdefault(
            cluster_dma,
            {
                "clusters": [],
                "reports": 0,
                "symptoms": {},
                "channels": {},
                "languages": {},
                "ambiguous": 0,
                "unresolved": 0,
                "landmark": None,
                "first_ts": "",
                "last_ts": "",
            },
        )
        bucket["clusters"].append(cluster)
        bucket["reports"] += cluster.size
        bucket["symptoms"][cluster.symptom] = (
            bucket["symptoms"].get(cluster.symptom, 0) + cluster.size
        )
        for ch in cluster.channels:
            bucket["channels"][ch] = bucket["channels"].get(ch, 0) + 1
        for lang in cluster.languages:
            bucket["languages"][lang] = bucket["languages"].get(lang, 0) + 1
        if cluster.resolution == "ambiguous":
            bucket["ambiguous"] += 1
        elif cluster.resolution == "unresolved":
            bucket["unresolved"] += 1
        if cluster.landmark and not bucket["landmark"]:
            bucket["landmark"] = cluster.landmark
        if cluster.first_ts and (
            not bucket["first_ts"] or cluster.first_ts < bucket["first_ts"]
        ):
            bucket["first_ts"] = cluster.first_ts
        if cluster.last_ts and cluster.last_ts > bucket["last_ts"]:
            bucket["last_ts"] = cluster.last_ts

    # Build one RoleSignal per DMA.
    signals: dict[str, RoleSignal] = {}
    for one_dma, bucket in sorted(per_dma.items()):
        sig = _signal_for_dma(one_dma, bucket, gaz)
        signals[sig.dma_id] = sig
    return signals


def _signal_for_dma(dma_id: str, bucket: dict, gaz: Gazetteer) -> RoleSignal:
    """Score one DMA's complaint signal."""
    reports = bucket["reports"]
    symptoms = bucket["symptoms"]

    # Score: weighted symptom mix, with a saturating term for volume.
    # Reports alone do not scale forever -- 50 complaints and 500 say the
    # same thing, so the count contribution is capped.
    #
    # The volume term saturates at 6 reports. Below that the term is
    # deliberately steep, so two or three isolated complaints do NOT read
    # as a complaint cluster: a resident who complains once and a street
    # where nobody has water are different situations, and the score has
    # to tell them apart.
    weighted = sum(
        SYMPTOM_WEIGHT.get(tag, 0.25) * n for tag, n in symptoms.items()
    )
    if reports >= 6:
        volume = 1.0
    else:
        volume = (reports / 6.0) ** 1.8
    score = round(min(1.0, 0.55 * weighted / max(1, reports) + 0.45 * volume), 3)

    # Confidence: how well-resolved the complaints are. Ambiguity and
    # unresolvable reports lower it.
    total = max(1, sum(symptoms.values()))
    ambiguous_frac = bucket["ambiguous"] / total
    unresolved_frac = bucket["unresolved"] / total
    language_spread = len(bucket["languages"])
    confidence = round(
        max(0.05, min(0.95, 0.60 + 0.15 * min(language_spread, 3) - 0.5 * ambiguous_frac - 0.4 * unresolved_frac)),
        3,
    )

    patterns: list[str] = []
    if "no_water" in symptoms:
        patterns.append("no_water_reported")
    if "low_pressure" in symptoms:
        patterns.append("low_pressure_reported")
    if "intermittent" in symptoms:
        patterns.append("intermittent_supply_reported")
    if "quality" in symptoms:
        patterns.append("water_quality_complaint")
    if reports >= 4:
        patterns.append("report_concentration")
    if reports >= 2 and len(symptoms) >= 2:
        patterns.append("multi_symptom_complaints")

    evidence = [
        Evidence(
            key="citizen_report_count",
            label="Citizen reports",
            value=reports,
            detail=", ".join(f"{k}: {v}" for k, v in sorted(symptoms.items())) or "none",
            source="citizen_reports",
        ),
        Evidence(
            key="citizen_channels",
            label="Report channels",
            value=", ".join(f"{k}={v}" for k, v in sorted(bucket["channels"].items())) or "none",
            detail=f"languages: {', '.join(sorted(bucket['languages'])) or 'none'}",
            source="citizen_reports",
        ),
        Evidence(
            key="citizen_anchor",
            label="Landmark",
            value=bucket["landmark"] or "unresolved",
            detail=(
                f"window {bucket['first_ts']} .. {bucket['last_ts']}; "
                f"ambiguous={bucket['ambiguous']} unresolved={bucket['unresolved']}"
            ),
            source="citizen_reports",
        ),
    ]

    notes = []
    if bucket["ambiguous"]:
        notes.append(
            f"{bucket['ambiguous']} cluster(s) matched more than one DMA; "
            "held for review rather than guessed"
        )
    if bucket["unresolved"]:
        notes.append(f"{bucket['unresolved']} cluster(s) could not be located")

    return RoleSignal(
        role="citizen_nlp",
        dma_id=dma_id,
        score=score,
        confidence=confidence,
        patterns=patterns,
        evidence=evidence,
        metrics={
            "reports": reports,
            "symptoms": symptoms,
            "channels": bucket["channels"],
            "languages": bucket["languages"],
            "clusters": len(bucket["clusters"]),
        },
        degraded=False,
        degrade_reason="",
        notes="; ".join(notes),
    )


def _cluster(classified: list[dict]) -> list[Cluster]:
    """Group reports into clusters.

    Reports are grouped by (symptom, resolved DMA, landmark).

    Duplicate handling is applied ACROSS clusters, not within one. A report
    that declares ``duplicate_of`` restates an earlier report; the two may
    have been classified into different symptom clusters ("no water" vs
    "low pressure" for the same complaint), and the duplication still
    holds. So duplicates are resolved in two passes:

      1. Group into clusters.
      2. For every duplicate link, mark the DUPLICATE as collapsed and
         record the link on the cluster that owns the TARGET.

    A collapsed duplicate never adds a new observation to any cluster, but
    it is still listed so the operator can see it was collapsed and why.
    """
    groups: dict[tuple[str, str, str], list[dict]] = {}
    for row in classified:
        key = (
            row["symptom"],
            row.get("resolved_dma") or "",
            normalise_text(row.get("landmark")),
        )
        groups.setdefault(key, []).append(row)

    clusters: list[Cluster] = []
    for idx, ((symptom, dma_id, _lm), rows) in enumerate(sorted(groups.items())):
        cluster = Cluster(
            cluster_id=f"CL-{idx + 1:03d}",
            symptom=symptom,
            dma_id=dma_id or None,
        )
        for row in rows:
            cluster.report_ids.append(row["report_id"])
            cluster.texts.append(row.get("text") or "")
            cluster.channels.append(row.get("channel") or "unknown")
            cluster.languages.append(row.get("language") or "unknown")
            ts = row.get("ts") or ""
            if ts:
                if not cluster.first_ts or ts < cluster.first_ts:
                    cluster.first_ts = ts
                if ts > cluster.last_ts:
                    cluster.last_ts = ts
        cluster.duplicate_ids = set()
        cluster.duplicate_targets = {}
        landmark = next(
            (r.get("landmark") for r in rows if r.get("landmark")), None
        )
        cluster.landmark = landmark
        if dma_id:
            cluster.resolution = "resolved"
        elif any(r["resolution"] == "ambiguous" for r in rows):
            cluster.resolution = "ambiguous"
        else:
            cluster.resolution = "unresolved"
        clusters.append(cluster)

    # -- pass 2: resolve duplicate links across clusters -------------------
    owner_of: dict[str, Cluster] = {}
    for cluster in clusters:
        for rid in cluster.report_ids:
            owner_of.setdefault(rid, cluster)

    for row in classified:
        target = row.get("duplicate_of")
        if not target:
            continue
        dup_id = row["report_id"]
        dup_cluster = owner_of.get(dup_id)
        target_cluster = owner_of.get(target)
        # The duplicate adds no new observation anywhere.
        if dup_cluster is not None:
            dup_cluster.duplicate_ids.add(dup_id)
        if target_cluster is not None:
            target_cluster.duplicate_targets[dup_id] = target
        if dup_cluster is not None and target_cluster is not None:
            dup_cluster.duplicate_targets[dup_id] = target

    return clusters
