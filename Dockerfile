FROM python:3.11-slim

# Create app directory
WORKDIR /usr/src/app

# Copy files
COPY requirements.txt ./
COPY chatbot_backend_with_cors.py ./

# Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Make the file executable
RUN chmod +x ./chatbot_backend_with_cors.py

# Set Python to buffer stdout and stderr
ENV PYTHONUNBUFFERED=1

# Run with correct module path 
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 chatbot_backend_with_cors:app
