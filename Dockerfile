FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy root files + Backend_CloudRun folder
COPY . .
# (this brings in ingest.py, Backend_CloudRun/embed.py, chatbot code, etc.)

EXPOSE 8080
CMD ["gunicorn", "chatbot_backend_with_cors:app", "--bind", "0.0.0.0:8080", "--workers=2"]
