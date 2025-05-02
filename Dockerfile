FROM python:3.11-slim

# Create app directory
WORKDIR /usr/src/app

# Copy files
COPY requirements.txt ./
COPY chatbot_backend_with_cors.py ./

# Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Make the file executable
RUN chmod +x ./chatbot_backend_with_cors.py

# Fix the issue: Create a Python package structure
# This allows Python to find the module
RUN mv chatbot_backend_with_cors.py app.py

# Run using the renamed file
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 app:app
