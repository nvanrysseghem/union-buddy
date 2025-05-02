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

# Verify the file exists and show contents of directory
RUN ls -la /app && \
    echo "Verifying Python can import the module..." && \
    python -c "import importlib.util; spec = importlib.util.spec_from_file_location('chatbot_backend_with_cors', '/app/chatbot_backend_with_cors.py'); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); print('Module successfully loaded')" || echo "Failed to import module"

# Run the application with standard module syntax
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 chatbot_backend_with_cors:app
