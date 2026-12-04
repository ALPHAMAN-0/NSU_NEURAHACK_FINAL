# One image for both services (ADR 0001, ADR 0007); a different start command per service.
FROM python:3.12-slim AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY nrw ./nrw
COPY config ./config
COPY tools ./tools
COPY data/generated ./data/generated
COPY ops ./ops

# nrwctl: a thin command-line client over the operator API (doc/08 s6).
RUN printf '#!/bin/sh\nexec python -m nrw.cli "$@"\n' > /usr/local/bin/nrwctl \
    && chmod +x /usr/local/bin/nrwctl \
    && useradd --create-home --uid 10001 nrw \
    && mkdir -p /var/lib/nrw \
    && chown -R nrw:nrw /var/lib/nrw /app

USER nrw

ENV DATA_PACK_DIR=/data_pack \
    GENERATED_DIR=/app/data/generated \
    POLICY_PATH=/app/config/policy-0.1.0.yaml \
    DB_PATH=/var/lib/nrw/nrw.db

EXPOSE 8000 8001
CMD ["uvicorn", "nrw.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]

# Load-test target: the same image plus Locust (ADR 0012). Built only for the loadtest profile.
FROM app AS loadtest
USER root
COPY requirements-loadtest.txt ./
RUN pip install -r requirements-loadtest.txt
USER nrw
