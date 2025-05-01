FROM python:3.11-slim

# Set working directory to root
WORKDIR /

# Copy your entire repo into the container root
COPY . .

# Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Run your Flask app via Gunicorn, from the root
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "chatbot_backend_with_cors:app"]
