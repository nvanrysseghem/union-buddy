FROM python:3.11-slim

# Set correct working dir where chatbot_backend_with_cors.py is located
WORKDIR /app

# Copy contents into /app
COPY Union_Buddy-main /app

# Install Python deps
RUN pip install --no-cache-dir -r requirements.txt

# Run the app
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "chatbot_backend_with_cors:app"]
