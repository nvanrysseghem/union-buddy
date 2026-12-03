# Use official Python image
FROM python:3.11-slim

WORKDIR /app

# Install dependencies first so this layer caches across code changes
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Application code and the static site
COPY . .

EXPOSE 8080

# Gunicorn, not Flask's development server. Threads rather than workers:
# every request spends its time waiting on OpenAI and Firestore, not on CPU.
CMD exec gunicorn --bind :${PORT:-8080} --workers 1 --threads 8 \
    --timeout 120 main:app
