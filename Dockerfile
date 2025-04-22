# ── Stage 1: build dependencies ─────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /app

# Install build dependencies
COPY Backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── Stage 2: final image ────────────────────────────────────────────────────
FROM python:3.11-slim

# Set working dir
WORKDIR /app

# Copy only the installed dependencies from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages/ /usr/local/lib/python3.11/site-packages/
COPY --from=builder /usr/local/bin/ /usr/local/bin/

# Copy your backend code
COPY Backend/ . 

# If your backend imports code or data from Datasets/, uncomment:
# COPY Datasets/ Datasets/

# (Optional) Copy your .env for local testing  
# COPY .env .

# Expose Flask/Gunicorn port
EXPOSE 8080

# Use Gunicorn for production‑grade serving
CMD ["gunicorn", "chatbot_backend_with_cors:app", "--bind", "0.0.0.0:8080", "--workers=2"]
