FROM python:3.11-slim

# Create a directory to hold the application
WORKDIR /usr/src/app

# Copy specific files needed for the application
COPY chatbot_backend_with_cors.py ./
COPY requirements.txt ./

# Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Make sure Python file is executable
RUN chmod +x ./chatbot_backend_with_cors.py

# Run the application - use the PORT env var from Cloud Run
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 --timeout 0 chatbot_backend_with_cors:app
