# Union Buddy chat backend, deployed to Cloud Run by cloudbuild.yaml
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Run as a regular user rather than root.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8080

# Cloud Run sets $PORT (8080). A single process with several threads keeps the
# cost guardrails in main.py (rate limits) shared by every request on an instance.
CMD exec gunicorn --bind ":${PORT:-8080}" --workers 1 --threads 8 --timeout 120 main:app
