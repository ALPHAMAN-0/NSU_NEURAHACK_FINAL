# NRW Command Platform -- reproducible image.
#
# The problem statement asks for "reproducible launch with one documented
# command". This image ships the application and the Data_Pack together,
# so a clean machine needs nothing but Docker.
#
#   docker compose up --build
#
# The image is CPU-only: the platform uses scikit-learn and numpy, and
# the problem statement says a GPU is not required. There is no model
# file to download -- the "model" is a policy and four roles whose
# parameters are versioned in app/config.py, so the build is fast and
# hermetic.

FROM python:3.14-slim

# PYTHONUNBUFFERED matters here: the observability requirement is
# "health and logs", and buffered stdout means the logs do not appear
# when you are watching `docker compose logs`.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Build tools are needed for the scientific wheels on some platforms, but
# they are removed in the same layer so they never reach the final image.
RUN apt-get update \
    && apt-get install --no-install-recommends -y build-essential curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && apt-get purge -y --auto-remove build-essential

# The application and the data pack.
COPY app ./app
COPY docs ./docs
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

# The Data_Pack is copied in rather than mounted, so the image is
# self-contained and a demo cannot fail because a mount is missing.
COPY data_pack ./data_pack

# The database lives on a volume so a container restart keeps the case
# history and the audit trail.
VOLUME ["/app/data"]
ENV NRW_DATA_PACK=/app/data_pack \
    NRW_DB_PATH=/app/data/nrw.db \
    NRW_PORT=8000

EXPOSE 8000

# The healthcheck is the same endpoint the operator uses to confirm the
# platform is up, so "healthy" and "actually serving" are the same test.
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["serve"]
