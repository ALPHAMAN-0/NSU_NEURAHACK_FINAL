#!/usr/bin/env bash
# NRW Command Platform -- native launcher (no Docker required).
#
#   ./run.sh            load the baseline if needed, then serve
#   ./run.sh ingest     load the baseline and exit
#   ./run.sh verify     run every verification gate
#   ./run.sh reset      rebuild the database from the Data_Pack
#
# The problem statement asks for "reproducible launch with one
# documented command or short documented sequence". Docker Compose is the
# primary answer; this script is the fallback for a machine with no
# Docker, which is a real possibility on a venue laptop.
#
# It creates a virtual environment, installs the dependencies, stages the
# Data_Pack, loads the baseline and starts the server.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_ROOT"

VENV="$REPO_ROOT/.venv"
PORT="${NRW_PORT:-8000}"
PYTHON="${PYTHON:-python3}"

# On Windows-under-git-bash the executable is `python`, not `python3`.
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    if command -v python >/dev/null 2>&1; then
        PYTHON=python
    else
        echo "error: no python interpreter found on PATH" >&2
        exit 1
    fi
fi

say() { printf '\n\033[1m==> %s\033[0m\n' "$1"; }

# -- 1. virtual environment ------------------------------------------------
if [ ! -d "$VENV" ]; then
    say "creating the virtual environment"
    "$PYTHON" -m venv "$VENV"
fi

# shellcheck disable=SC1091
source "$VENV/bin/activate"

say "installing the dependencies"
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt

# -- 2. the Data_Pack ------------------------------------------------------
say "locating the Data_Pack"
python docker/stage_data_pack.py

# -- 3. the database --------------------------------------------------------
CMD="${1:-serve}"

case "$CMD" in
    serve)
        say "loading the baseline if the database is empty"
        python -m app.ingest.loader

        say "starting the platform on http://localhost:$PORT"
        echo "    operator UI:  http://localhost:$PORT"
        echo "    health check:  curl http://127.0.0.1:$PORT/api/health"
        echo ""
        NRW_PORT="$PORT" python -m app.api.main
        ;;

    ingest)
        say "loading the baseline"
        python -m app.ingest.loader
        ;;

    reset)
        say "rebuilding the database from the Data_Pack"
        rm -f data/nrw.db data/nrw.db-wal data/nrw.db-shm
        python -m app.ingest.loader
        ;;

    verify)
        say "running the verification gates"
        status=0
        for gate in \
            app.ingest.verify_phase1 \
            app.fusion.verify_fusion \
            app.roles.verify_nlp \
            app.api.verify_api \
            app.web.verify_ui \
            app.resilience.verify_resilience \
            app.ingest.verify_incidents \
            app.ingest.verify_containment
        do
            echo ""
            echo "--- $gate ---"
            python -m "$gate" || status=1
        done
        exit $status
        ;;

    *)
        echo "usage: $0 [serve|ingest|reset|verify]" >&2
        exit 2
        ;;
esac
