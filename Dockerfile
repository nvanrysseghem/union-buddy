FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Copy ONLY the necessary files
COPY chatbot_backend_with_cors.py /app/
COPY requirements.txt /app/

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Make sure the Python file is executable
RUN chmod +x /app/chatbot_backend_with_cors.py

# Set environment variables
ENV PORT=8080

# Run the app with debug logging
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--log-level", "debug", "chatbot_backend_with_cors:app"]
