#!/bin/sh
# NRW Command Platform -- container entrypoint.
#
# The commands are deliberately few:
#
#   serve      load the baseline if the database is empty, then run the
#              API server (the default)
#   ingest     load the baseline and exit
#   verify     run every verification gate and exit
#   shell      drop into a shell
#
# The baseline load happens automatically because the platform must be
# usable the moment it starts: an operator opening the UI before the
# first ingest should see an empty queue with an explanation, not a
# stack trace.

set -eu

DATA_PACK="${NRW_DATA_PACK:-/app/data_pack}"
DB_PATH="${NRW_DB_PATH:-/app/data/nrw.db}"
PORT="${NRW_PORT:-8000}"

export NRW_DATA_PACK NRW_DB_PATH NRW_PORT

# Inside a container the server must listen on every interface, because
# Docker publishes the port from the container's network namespace --
# binding the loopback address would make the published port dead. The
# native launcher leaves NRW_HOST unset so it can serve both IPv4 and
# IPv6 loopback; here we want all interfaces, so set it explicitly.
export NRW_HOST=0.0.0.0

mkdir -p "$(dirname "$DB_PATH")"

# Wait for the database to be usable. On a first run with a fresh volume
# this is instant; it matters when the volume is on a network mount.
i=0
while [ "$i" -lt 30 ]; do
    if python -c "
import sys
from pathlib import Path
sys.path.insert(0, '/app')
from app import config
Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
from app import storage
storage.get_conn()
" 2>/dev/null; then
        break
    fi
    i=$((i + 1))
    sleep 1
done

cmd="${1:-serve}"

case "$cmd" in
    serve)
        echo "nrw: data pack  = $DATA_PACK"
        echo "nrw: database   = $DB_PATH"
        echo "nrw: loading the baseline if the database is empty"
        python -m app.ingest.loader || true
        echo "nrw: starting the API server on port $PORT"
        exec python -m app.api.main
        ;;

    ingest)
        echo "nrw: loading the baseline"
        exec python -m app.ingest.loader
        ;;

    verify)
        echo "nrw: running the verification gates"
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
            echo "nrw: === $gate ==="
            python -m "$gate" || status=1
        done
        exit $status
        ;;

    shell)
        exec /bin/sh
        ;;

    *)
        exec "$@"
        ;;
esac
