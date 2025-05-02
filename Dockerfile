FROM python:3.11-slim

WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY chatbot_backend_with_cors.py .

# Make sure Python outputs are sent straight to terminal
ENV PYTHONUNBUFFERED=1

# Set PORT environment variable default
ENV PORT=8080

# Run the application
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 chatbot_backend_with_cors:app
