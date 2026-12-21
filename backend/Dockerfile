FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app
COPY scripts ./scripts
COPY alembic ./alembic
COPY alembic.ini .
RUN useradd --system --uid 10001 appuser && mkdir -p /app/uploads && chown -R appuser /app/uploads
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status==200 else 1)"
# Single process: the login rate limiter is in-process; move it to Redis before scaling out.
# Idempotent bootstrap (create missing tables, get-or-create seed data, first admin if no
# users) then serve. Once an Alembic baseline exists, replace init_db with `alembic upgrade head`.
CMD ["sh", "-c", "python -m scripts.init_db && python -m scripts.seed && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips '*'"]
