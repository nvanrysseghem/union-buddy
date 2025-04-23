#!/usr/bin/env python3

import os
import json
import logging
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
from openai import OpenAI
from google.cloud import aiplatform

# Load local .env (for dev); ignored in Cloud Run
load_dotenv()

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

# Environment variables (set these in Cloud Run)
API_KEY            = os.getenv("OPENAI_API_KEY")
PROJECT_ID         = os.getenv("PROJECT_ID")
LOCATION           = os.getenv("LOCATION", "us-central1")
INDEX_ENDPOINT_ID  = os.getenv("INDEX_ENDPOINT_ID")   # full path: projects/.../locations/.../indexEndpoints/...
DEPLOYED_INDEX_ID  = os.getenv("DEPLOYED_INDEX_ID")   # just the DeployedIndex ID
NUM_NEIGHBORS      = int(os.getenv("NUM_NEIGHBORS", 5))

# Initialize clients
openai_client = OpenAI(api_key=API_KEY)
aiplatform.init(project=PROJECT_ID, location=LOCATION)
endpoint = aiplatform.MatchingEngineIndexEndpoint(
    index_endpoint_name=INDEX_ENDPOINT_ID
)

app = Flask(__name__)
CORS(app)

@app.route("/health", methods=["GET"])
def health():
    return jsonify(status="ok")

@app.route("/chat", methods=["POST"])
def chat():
    payload  = request.get_json(silent=True) or {}
    # Accept either "message" or "question" as the key
    question = payload.get("message") or payload.get("question")
    if not question:
        return jsonify(error="No message provided"), 400

    # 1) Embed the query
    try:
        emb_resp = openai_client.embeddings.create(
            model="text-embedding-3-small",
            input=[question]
        )
        query_vec = emb_resp.data[0].embedding
    except Exception as e:
        logging.error(f"Embedding error: {e}")
        return jsonify(error="Failed to embed query"), 500

    # 2) Retrieve nearest neighbors
    try:
        result    = endpoint.find_neighbors(
            deployed_index_id=DEPLOYED_INDEX_ID,
            queries=[query_vec],
            num_neighbors=NUM_NEIGHBORS
        )
        neighbors = result[0].neighbors
        contexts  = [
            json.loads(n.datapoint.datapoint_struct["data"])["text"]
            for n in neighbors
        ]
    except Exception as e:
        logging.error(f"Vector search error: {e}")
        return jsonify(error="Vector search failed"), 500

    # 3) Build prompt
    context_str = "\n---\n".join(contexts)
    messages    = [
        {
            "role": "system",
            "content": "You are an assistant answering questions about the UAW-Stellantis contract."
        },
        {
            "role": "user",
            "content": f"Context:\n{context_str}\n\nQuestion: {question}\nAnswer:"
        }
    ]

    # 4) Generate completion
    try:
        chat_resp = openai_client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=messages,
            temperature=0.0,
            max_tokens=500
        )
        answer = chat_resp.choices[0].message.content.strip()
    except Exception as e:
        logging.error(f"Chat completion error: {e}")
        return jsonify(error="Failed to generate answer"), 500

    return jsonify(answer=answer)

if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    app.run(host="0.0.0.0", port=port)
