# Use a minimal Python base image
FROM python:3.11-slim

# Set the working directory
WORKDIR /app

# Copy app files
COPY requirements.txt requirements.txt
COPY chatbot_backend_with_cors.py chatbot_backend_with_cors.py

# Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Expose the default Flask port
EXPOSE 8080

# Run the app
CMD ["python", "chatbot_backend_with_cors.py"]
