"""Stage the Data_Pack into the repository for a Docker build.

Run:  python docker/stage_data_pack.py

The Data_Pack is provided by the organisers, not by us, so it is not
committed to the repository -- but the Docker image needs it at build
time, because the image must be self-contained: a demo must not fail
because a volume mount was forgotten.

So this script copies the pack into ./data_pack, which the Dockerfile
then COPYs into the image. The copy is what makes `docker compose up`
a single command on a clean machine.

The search order mirrors app/config.py, so the script finds the pack
exactly where the application would find it:

  1. $NRW_DATA_PACK, if set
  2. ../NeuraHack 2026 - AI Hackathon Final/Data_Pack/Data_Pack
  3. ../Data_Pack/Data_Pack
  4. ./data_pack (already staged)

The staged copy is git-ignored, so this never pollutes the history.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

CANDIDATES = [
    REPO_ROOT / "data_pack",
    REPO_ROOT.parent / "NeuraHack 2026 - AI Hackathon Final" / "Data_Pack" / "Data_Pack",
    REPO_ROOT.parent / "Data_Pack" / "Data_Pack",
]


def find_pack() -> Path | None:
    """Locate a Data_Pack root -- the folder holding samples/ and schemas/."""
    env = os.environ.get("NRW_DATA_PACK")
    if env:
        p = Path(env)
        if (p / "samples").is_dir() and (p / "schemas").is_dir():
            return p
        print(f"  NRW_DATA_PACK points at {p}, which is not a Data_Pack root")
        return None

    for cand in CANDIDATES:
        if (cand / "samples").is_dir() and (cand / "schemas").is_dir():
            return cand
    return None


def main() -> int:
    print("Staging the Data_Pack for the Docker build")

    source = find_pack()
    if source is None:
        print("")
        print("  The Data_Pack was not found.")
        print("")
        print("  Put it in one of these places:")
        for cand in CANDIDATES:
            print(f"    {cand}")
        print("")
        print("  or set NRW_DATA_PACK to the folder containing samples/ and")
        print("  schemas/:")
        print("")
        print("    set NRW_DATA_PACK=C:\\path\\to\\Data_Pack")
        print("    python docker/stage_data_pack.py")
        return 1

    target = REPO_ROOT / "data_pack"

    if source.resolve() == target.resolve():
        print(f"  already staged at {target}")
        return 0

    print(f"  source: {source}")
    print(f"  target: {target}")

    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)

    # Count what was copied, so a truncated copy cannot pass silently.
    samples = list((target / "samples").glob("*"))
    schemas = list((target / "schemas").glob("*"))
    scenarios = [d for d in (target / "scenarios").glob("*") if d.is_dir()]

    print(f"  staged {len(samples)} sample files, "
          f"{len(schemas)} schemas, {len(scenarios)} scenarios")

    missing = [d for d in ("samples", "schemas", "scenarios") if not (target / d).is_dir()]
    if missing:
        print(f"  ERROR: the staged pack is missing {missing}")
        return 1

    print("  done. Now: docker compose up --build")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
