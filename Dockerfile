FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY chatbot_backend_with_cors.py .

# Verify file was copied correctly
RUN ls -la /app && echo "Files in container:"

# Make sure Python outputs are sent straight to terminal
ENV PYTHONUNBUFFERED=1

# Set PORT environment variable default
ENV PORT=8080

# Set PYTHONPATH to include the current directory
ENV PYTHONPATH="/app:${PYTHONPATH}"

# Run the application with explicit options
CMD exec gunicorn --chdir /app --bind :$PORT --workers 1 --threads 8 chatbot_backend_with_cors:app
