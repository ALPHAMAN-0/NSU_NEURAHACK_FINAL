FROM python:3.14-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NRW_HOST=0.0.0.0 \
    NRW_PORT=8000 \
    NRW_DB_PATH=/app/var/nrw.db

RUN mkdir -p /app/var

COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt

COPY app/ ./app/
COPY roles/ ./roles/
COPY src/ ./src/
COPY scripts/ ./scripts/
COPY data/Data_Pack/ ./data/Data_Pack/
COPY tests/ ./tests/
COPY loadtest.py .

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
