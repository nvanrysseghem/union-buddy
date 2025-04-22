# Backend/Dockerfile
FROM python:3.11-slim

# 1) Install dependencies
WORKDIR /app
COPY Backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2) Copy only the service code (and shared library if needed)
COPY Backend/ .
# If your Backend code imports from Datasets/, uncomment the next line:
# COPY Datasets/ Datasets/

# 3) Expose port and run
EXPOSE 8080
CMD ["gunicorn", "chatbot_backend_with_cors:app", "--bind", "0.0.0.0:8080", "--workers=2"]
