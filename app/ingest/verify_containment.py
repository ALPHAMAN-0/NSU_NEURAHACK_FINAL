"""Verify that the verification suite does not contaminate the demo database.

Run:  python -m app.ingest.verify_containment

WHAT THIS IS FOR
----------------
The demo database (``data/nrw.db``) is the submission artefact.  A judge
who runs ``run.bat verify`` and then opens the UI must see the baseline
that the Data_Pack describes -- not the residue of the checks.

MEASURED (2026-12-04, during a three-way branch comparison): the demo
database reported DHN-003 at priority 0.276 instead of the baseline
0.345, and the cause was that the gate suite ran against the LIVE
database and Scenario C edits a baseline row in place.  Every gate now
redirects to its own throwaway database (see ``app/ingest/gate_db.py``),
and this gate is the proof that the redirect works for all of them.

HOW IT PROVES IT
----------------
This gate does not merely hash the demo database and hope.  It:

1. takes a LOGICAL fingerprint of the demo database -- every row of
   every table, in a stable order -- because hashing the BYTES of the
   file is a vacuous check here.  ``data/nrw.db`` runs in WAL mode, so a
   write is appended to the ``-wal`` sidecar and the main file's bytes
   do not change.  A negative control confirmed it: a deliberate UPDATE
   left the byte hash identical while the row was demonstrably changed.

2. runs EVERY other gate as a subprocess, against the real demo
   database's untouched state, and

3. re-fingerprints afterwards and requires the logical hash to be
   identical.

The negative control matters as much as the check.  ``--sabotage`` makes
this gate deliberately corrupt the demo database and then asserts that
the containment check CATCHES it.  A check that cannot fail proves
nothing, so the check is shown to fire.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DB = REPO_ROOT / "data" / "nrw.db"

PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"
_results: list[tuple[bool, str]] = []

# Every gate that mutates state. The browser gate is included: it starts
# its OWN server on a throwaway database, so it belongs here like the
# others.
GATES = [
    "app.ingest.verify_phase1",
    "app.fusion.verify_fusion",
    "app.roles.verify_nlp",
    "app.api.verify_api",
    "app.web.verify_ui",
    "app.resilience.verify_resilience",
    "app.ingest.verify_incidents",
    "app.web.verify_browser",
]


def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def check(ok: bool, label: str, detail: str = "") -> bool:
    _results.append((ok, label))
    mark = PASS if ok else FAIL
    line = f"[{mark}] {label}"
    if detail:
        line += f"\n        {detail}"
    print(line)
    return ok


def logical_fingerprint(path: Path) -> str:
    """blake2b over the LOGICAL content of a SQLite database.

    MEASURED: hashing the bytes of the ``.db`` file is a vacuous check
    for this database.  It runs in WAL mode, so a write is appended to
    the ``-wal`` sidecar and the main file's bytes do not change.  A
    negative control confirmed it -- a deliberate UPDATE left the byte
    hash identical while the row was demonstrably changed.

    So the fingerprint is taken over the database's CONTENT: every row of
    every table, in a stable order, hashed into one digest.  That changes
    when a row is inserted, updated or deleted, whether the change
    landed in the main file or in the WAL, and it is independent of
    SQLite's page layout and checkpoint timing.

    Opened read-only, so this function cannot modify the artefact it is
    measuring.
    """
    if not path.exists():
        return "<absent>"
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return "<unreadable>"
    try:
        digest = hashlib.blake2b(digest_size=8)
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        for table in sorted(tables):
            digest.update(table.encode("utf-8"))
            cols = [
                r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()
            ]
            rows = conn.execute(f"SELECT * FROM {table}").fetchall()
            for row in sorted(rows, key=lambda r: tuple(str(c) for c in r)):
                digest.update(repr((cols, row)).encode("utf-8"))
        return digest.hexdigest()
    finally:
        conn.close()


def byte_fingerprint(path: Path) -> str:
    """blake2b over the raw file bytes. Kept only for the negative control."""
    if not path.exists():
        return "<absent>"
    return hashlib.blake2b(path.read_bytes(), digest_size=8).hexdigest()


def _sabotage(demo_db: Path) -> str:
    """Deliberately corrupt the demo database, for the negative control."""
    conn = sqlite3.connect(str(demo_db))
    try:
        conn.execute(
            "UPDATE dma_metrics SET data_quality_flags = 'sabotage_control' "
            "WHERE dma_id = 'DMA-DHN-003'"
        )
        conn.commit()
    finally:
        conn.close()
    return "UPDATE dma_metrics SET data_quality_flags='sabotage_control' " \
           "WHERE dma_id='DMA-DHN-003'"


def _restore(demo_db: Path) -> None:
    """Undo the negative control by rebuilding the database from the pack."""
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(demo_db) + suffix)
        if candidate.exists():
            try:
                candidate.unlink()
            except OSError:
                pass
    subprocess.run(
        [sys.executable, "-m", "app.ingest.loader"],
        cwd=str(REPO_ROOT),
        check=True,
        capture_output=True,
    )


def run_negative_control() -> None:
    """Prove the containment check can actually FAIL.

    A check that cannot fail proves nothing. So the demo database is
    deliberately corrupted and the check is required to notice.
    """
    print("-" * 74)
    print("NEGATIVE CONTROL -- proving the check can fail")
    print("-" * 74)

    if not DEMO_DB.exists():
        check(False, "the demo database exists for the negative control")
        return

    before_logical = logical_fingerprint(DEMO_DB)
    before_bytes = byte_fingerprint(DEMO_DB)

    statement = _sabotage(DEMO_DB)

    after_logical = logical_fingerprint(DEMO_DB)
    after_bytes = byte_fingerprint(DEMO_DB)

    check(
        before_logical != after_logical,
        "the LOGICAL fingerprint detects a deliberate corruption",
        f"before={before_logical} after={after_logical}",
    )

    # This is the trap worth naming. The byte fingerprint may NOT move,
    # because WAL mode keeps the write in the sidecar. That is exactly
    # why the byte hash is not used for containment.
    if before_bytes == after_bytes:
        print(
            "        NOTE: the byte fingerprint did NOT move "
            "(WAL sidecar) -- this is why containment uses the logical "
            "fingerprint, and it is recorded here as evidence."
        )
    else:
        print(
            "        NOTE: the byte fingerprint moved this time "
            "(checkpointed), which is why it cannot be relied on alone."
        )

    _restore(DEMO_DB)

    restored_logical = logical_fingerprint(DEMO_DB)
    check(
        restored_logical == before_logical,
        "the demo database is restored to its original content",
        f"before={before_logical} restored={restored_logical}",
    )

    _ = statement


def run_suite_containment() -> None:
    """Run every other gate and require the demo database not to move."""
    print("-" * 74)
    print("SUITE CONTAINMENT -- running every gate")
    print("-" * 74)

    if not DEMO_DB.exists():
        check(
            False,
            "the demo database exists",
            f"{DEMO_DB} not found -- run `python -m app.ingest.loader` first",
        )
        return

    before = logical_fingerprint(DEMO_DB)
    print(f"  demo logical fingerprint (before): {before}\n")

    for gate in GATES:
        proc = subprocess.run(
            [sys.executable, "-m", gate],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        summary = ""
        for line in (proc.stdout or "").splitlines():
            if "GATE:" in line:
                summary = line.strip()
        ok = proc.returncode == 0
        check(
            ok,
            f"{gate} passes and leaves the demo database alone",
            f"exit={proc.returncode} {summary}",
        )

    after = logical_fingerprint(DEMO_DB)
    check(
        before == after,
        "the demo database content is IDENTICAL after the whole gate suite",
        f"before={before} after={after}",
    )


def main() -> int:
    _force_utf8_stdout()
    print("=" * 74)
    print("CONTAINMENT VERIFICATION -- the gates must not touch the artefact")
    print("=" * 74)
    print()
    print(f"  demo database: {DEMO_DB}")
    print()

    run_suite_containment()
    print()
    run_negative_control()

    print()
    passed = sum(1 for ok, _ in _results if ok)
    failed = len(_results) - passed
    print("=" * 74)
    print(f"CONTAINMENT GATE: {passed} passed, {failed} failed")
    print("=" * 74)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
