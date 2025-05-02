WORKDIR /app
COPY Union_Buddy-main/ .
CMD exec gunicorn chatbot_backend_with_cors:app --bind :$PORT --workers 1 --threads 8 --timeout 0
