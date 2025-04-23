#!/usr/bin/env python3
import os
import json
import logging
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
from openai import OpenAI
from google.cloud import aiplatform

# 1) Load local .env if present (harmless in prod)
load_dotenv()

# 2) Configure logging to include stack traces
logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

# 3) Grab everything from env-vars (you said you already set these in Cloud Run)
API_KEY           = os.getenv("OPENAI_API_KEY")
PROJECT_ID        = os.getenv("PROJECT_ID")
LOCATION          = os.getenv("LOCATION", "us-central1")
INDEX_ENDPOINT_ID = os.getenv("INDEX_ENDPOINT_ID")       # full resource path!
DEPLOYED_INDEX_ID = os.getenv("DEPLOYED_INDEX_ID")
NUM_NEIGHBORS     = int(os.getenv("NUM_NEIGHBORS", 5))

# 4) Initialize clients
openai_client = OpenAI(api_key=API_KEY)
aiplatform.init(project=PROJECT_ID, location=LOCATION)
endpoint = aiplatform.MatchingEngineIndexEndpoint(
    index_endpoint_name=INDEX_ENDPOINT_ID
)

# 5) Flask app with CORS
app = Flask(__name__)
CORS(app)

@app.route("/health", methods=["GET"])
def health():
    return jsonify(status="ok")

@app.route("/chat", methods=["POST"])
def chat():
    payload = request.get_json(silent=True) or {}
    question = payload.get("message")
    if not question:
        return jsonify(error="No message provided"), 400

    # ——————————————————————————
    # Embed the user’s question
    try:
        emb_resp = openai_client.embeddings.create(
            model="text-embedding-3-small",
            input=[question]
        )
        query_vec = emb_resp.data[0].embedding
    except Exception:
        logging.exception("Embedding error")
        return jsonify(error="Failed to embed query"), 500

    # ——————————————————————————
    # Vector search
    try:
        search_result = endpoint.find_neighbors(
            deployed_index_id=DEPLOYED_INDEX_ID,
            queries=[query_vec],
            num_neighbors=NUM_NEIGHBORS
        )
        neighbors = search_result[0].neighbors
        contexts = [
            json.loads(n.datapoint.datapoint_struct["data"])["text"]
            for n in neighbors
        ]
    except Exception:
        logging.exception("Vector search error")
        return jsonify(error="Vector search failed"), 500

    # ——————————————————————————
    # Build the chat prompt
    context_str = "\n---\n".join(contexts)
    messages = [
        {
            "role": "system",
            "content": "You are an assistant answering questions about the UAW-Stellantis contract."
        },
        {
            "role": "user",
            "content": f"Context:\n{context_str}\n\nQuestion: {question}\nAnswer:"
        }
    ]

    # ——————————————————————————
    # Call ChatCompletion
    try:
        chat_resp = openai_client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=messages,
            temperature=0.0,
            max_tokens=500
        )
        answer = chat_resp.choices[0].message.content.strip()
    except Exception:
        logging.exception("Chat completion error")
        return jsonify(error="Failed to generate answer"), 500

    return jsonify(answer=answer)

if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    app.run(host="0.0.0.0", port=port)
