# Dockerfile
FROM python:3.11-slim

# 1) Install dependencies
WORKDIR /app
COPY Backend_Service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2) Copy only the service code
COPY Backend_Service/ .  
# If your code imports from other directories, uncomment and modify:
# COPY OtherDirectory/ OtherDirectory/

# 3) Expose port and run
EXPOSE 8080
CMD ["gunicorn", "chatbot_backend_with_cors:app", "--bind", "0.0.0.0:8080", "--workers=2"]
