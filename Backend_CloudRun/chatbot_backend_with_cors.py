#!/usr/bin/env python3

import os import sys import json import logging from flask import Flask, request, jsonify from flask_cors import CORS from openai import OpenAI from google.cloud import aiplatform

# Configure logging

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper() numeric_level = getattr(logging, LOG_LEVEL, logging.INFO)

logging.basicConfig( level=numeric_level, format='[%(levelname)s] %(asctime)s %(name)s: %(message)s', datefmt='%Y-%m-%d %H:%M:%S', ) logger = logging.getLogger(name)

# Load environment variables

API_KEY = os.getenv("OPENAI_API_KEY") PROJECT_ID = os.getenv("PROJECT_ID") LOCATION = os.getenv("LOCATION", os.getenv("REGION", "us-central1")) INDEX_ENDPOINT_NAME = os.getenv("INDEX_ENDPOINT_NAME") DEPLOYED_INDEX_ID = os.getenv("DEPLOYED_INDEX_ID") NUM_NEIGHBORS = int(os.getenv("NUM_NEIGHBORS", "5"))

missing = [k for k in ("API_KEY", "PROJECT_ID", "INDEX_ENDPOINT_NAME", "DEPLOYED_INDEX_ID") if not globals().get(k)] if missing: logger.error(f"Missing required config: {missing}") sys.exit(1)

# Initialize OpenAI and Vertex AI clients

openai_client = OpenAI(api_key=API_KEY)
aiplatform.init(project=PROJECT_ID, location=LOCATION)

endpoint = aiplatform.MatchingEngineIndexEndpoint( index_endpoint_name=INDEX_ENDPOINT_NAME )

# Create Flask app

app = Flask(name)
CORS(app)

@app.route("/health", methods=["GET"]) def health(): return jsonify(status="ok")

@app.route("/chat", methods=["POST"]) def chat(): payload = request.get_json(silent=True) or {} question = payload.get("message") if not question: return jsonify(error="No message provided"), 400

# Embed user question
try:
    emb = openai_client.embeddings.create(
        model="text-embedding-3-small",
        input=question
    )
    vec = emb.data[0].embedding
except Exception:
    logger.exception("Embedding error")
    return jsonify(error="Embedding failed"), 500

# Perform vector search
try:
    resp = endpoint.find_neighbors(
        deployed_index_id=DEPLOYED_INDEX_ID,
        queries=[vec],
        num_neighbors=NUM_NEIGHBORS
    )
    contexts = [
        json.loads(n.datapoint.datapoint_struct.get("data", "{}")).get("text", "")
        for n in resp[0].neighbors
    ]
except Exception:
    logger.exception("Vector search error")
    return jsonify(error="Vector search failed"), 500

# Generate completion
system = "You are an assistant about the UAW-Stellantis contract."
user_prompt = (
    "Context:\n---\n" +
    "\n\n".join(contexts) +
    f"\n\nQuestion: {question}\nAnswer:"
)

try:
    chat_resp = openai_client.chat.completions.create(
        model="gpt-3.5-turbo",
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user_prompt}
        ],
        temperature=0.0,
        max_tokens=500
    )
    answer = chat_resp.choices[0].message.content.strip()
except Exception:
    logger.exception("Chat completion error")
    return jsonify(error="Completion failed"), 500

return jsonify(answer=answer)

#Run app

if name == "main": port = int(os.getenv("PORT", "8080")) app.run(host="0.0.0.0", port=port)
