# Dockerfile for Backend Service
FROM python:3.11-slim

# 1) Install dependencies
WORKDIR /app
# Corrected path to copy requirements.txt
COPY Backend_Service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2) Copy the service code
# Corrected path to copy the backend service code
COPY Backend_Service/ .
# If your Backend code imports from Datasets/, uncomment the next line
# and make sure Datasets/ exists at the root level:
# COPY Datasets/ Datasets/

# 3) Expose port and run (using the correct Python file name)
EXPOSE 8080
CMD ["gunicorn", "chatbot_backend_with_cors:app", "--bind", "0.0.0.0:8080", "--workers=2"]
