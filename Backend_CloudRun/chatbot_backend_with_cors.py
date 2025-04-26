#!/usr/bin/env python3

import os 
import sys 
import json 
import logging
from openai import OpenAI 
from google.cloud import aiplatform 
from flask import Flask, request, jsonify 
from flask_cors import CORS

# Configure logging (INFO by default)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper() numeric_level = getattr(logging, LOG_LEVEL, logging.INFO) logging.basicConfig( level=numeric_level, format="[%(levelname)s] %(asctime)s %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S", ) logger = logging.getLogger(name)

# Load your OpenAI API key from env var only

API_KEY = os.getenv("OPENAI_API_KEY") if API_KEY: logger.info("OPENAI_API_KEY is set") else: logger.error("❌ OPENAI_API_KEY missing. Exiting.") sys.exit(1)

# Load & validate other config

PROJECT_ID = os.getenv("PROJECT_ID")

# Support either LOCATION or REGION

LOCATION = os.getenv("LOCATION", os.getenv("REGION", "us-central1")) INDEX_ENDPOINT_NAME = os.getenv("INDEX_ENDPOINT_NAME") DEPLOYED_INDEX_ID = os.getenv("DEPLOYED_INDEX_ID") NUM_NEIGHBORS = int(os.getenv("NUM_NEIGHBORS", "5"))

required_configs = { "PROJECT_ID": PROJECT_ID, "INDEX_ENDPOINT_NAME": INDEX_ENDPOINT_NAME, "DEPLOYED_INDEX_ID": DEPLOYED_INDEX_ID, } missing = [key for key, value in required_configs.items() if not value] if missing: logger.error(f"Missing required config: {missing}. Exiting.") sys.exit(1)

# Initialize OpenAI & Vertex AI clients

openai_client = OpenAI(api_key=API_KEY) aiplatform.init(project=PROJECT_ID, location=LOCATION) endpoint = aiplatform.MatchingEngineIndexEndpoint(index_endpoint_name=INDEX_ENDPOINT_NAME)

# Flask app with CORS

app = Flask(name) CORS(app)

@app.route("/health", methods=["GET"]) def health(): return jsonify(status="ok")

@app.route("/chat", methods=["POST"]) def chat(): payload = request.get_json(silent=True) or {} question = payload.get("message") if not question: return jsonify(error="No message provided"), 400

# Embed
try:
    emb = openai_client.embeddings.create(
        model="text-embedding-3-small",
        input=question
    )
    vec = emb.data[0].embedding
except Exception:
    logger.exception("Embedding error")
    return jsonify(error="Embedding failed"), 500

# Vector search
try:
    resp = endpoint.find_neighbors(
        deployed_index_id=DEPLOYED_INDEX_ID,
        queries=[vec],
        num_neighbors=NUM_NEIGHBORS
    )
    contexts = [
        json.loads(n.datapoint.datapoint_struct.get("data", "{}"))
        .get("text", "")
        for n in resp[0].neighbors
    ]
except Exception:
    logger.exception("Vector search error")
    return jsonify(error="Vector search failed"), 500

# Chat completion
system_message = "You are an assistant about the UAW-Stellantis contract."
user_prompt = (
    "Context:\n---\n" +
    "\n\n".join(contexts) +
    f"\n\nQuestion: {question}\nAnswer:"
)
try:
    chat_resp = openai_client.chat.completions.create(
        model="gpt-3.5-turbo",
        messages=[
            {"role": "system", "content": system_message},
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

if name == "main": port = int(os.getenv("PORT", "8080")) app.run(host="0.0.0.0", port=port)

