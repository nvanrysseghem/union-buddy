FROM python:3.11-slim

WORKDIR /app

COPY Backend_CloudRun/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY Backend_CloudRun/ .

EXPOSE 8080
CMD ["gunicorn", "chatbot_backend_with_cors:app", "--bind", "0.0.0.0:8080", "--workers=2"]
