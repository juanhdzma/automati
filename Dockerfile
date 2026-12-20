FROM python:3.15-slim-trixie

# Unbuffered so uvicorn logs show up in Portainer in real time.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Dependencies get their own layer: editing the code does not reinstall them.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ src/

# The service only writes to /data (SQLite and the TV certificate). It is created and chowned
# here: a volume mounted by Docker without an owner would make the non-root process fail with
# "attempt to write a readonly database".
RUN useradd --no-create-home --uid 1000 automati \
    && mkdir -p /data \
    && chown automati:automati /data
USER automati

VOLUME ["/data"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=4)"]

CMD ["uvicorn", "automati.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--limit-concurrency", "50", "--timeout-keep-alive", "5"]
