# Use an official lightweight Python image
FROM python:3.11-slim

# Set the working directory
WORKDIR /app

# Copy everything from your repo
COPY . .

# Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Start the app with Gunicorn
CMD exec gunicorn chatbot_backend_with_cors:app --bind :$PORT --workers 1 --threads 8 --timeout 0
