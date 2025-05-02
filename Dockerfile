FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Copy all files from the repository root
COPY . /app/

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Verify the application file exists
RUN ls -la /app && \
    if [ ! -f "/app/chatbot_backend_with_cors.py" ]; then \
    echo "ERROR: chatbot_backend_with_cors.py not found in /app"; \
    exit 1; \
    fi

# Set environment variables
ENV PORT=8080

# Run the app with increased logging
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--log-level", "debug", "chatbot_backend_with_cors:app"]
