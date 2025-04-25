#!/usr/bin/env python3
import os
import sys
import json
import logging

# 0) (optional) if you’re still carrying python-dotenv in your requirements, 
#    this will no-op when there’s no .env file, but you can safely remove it later.
from dotenv import load_dotenv  
load_dotenv()

# 1) configure logging as early as possible
logging.basicConfig(
    level=logging.DEBUG,
    format="[%(levelname)s] %(asctime)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# 2) grab and log your key so you can see if it’s really there
API_KEY = os.getenv("OPENAI_API_KEY")
logging.debug(f"→ OPENAI_API_KEY = {API_KEY!r}")

if not API_KEY:
    logging.error("❌ OPENAI_API_KEY is not set in the environment!")
    sys.exit(1)

PROJECT_ID        = os.getenv("PROJECT_ID")
LOCATION          = os.getenv("LOCATION", "us-central1")
INDEX_ENDPOINT_ID = os.getenv("INDEX_ENDPOINT_ID")
DEPLOYED_INDEX_ID = os.getenv("DEPLOYED_INDEX_ID")
NUM_NEIGHBORS     = int(os.getenv("NUM_NEIGHBORS", 5))

logging.debug(f"→ PROJECT_ID        = {PROJECT_ID!r}")
logging.debug(f"→ LOCATION          = {LOCATION!r}")
logging.debug(f"→ INDEX_ENDPOINT_ID = {INDEX_ENDPOINT_ID!r}")
logging.debug(f"→ DEPLOYED_INDEX_ID = {DEPLOYED_INDEX_ID!r}")
logging.debug(f"→ NUM_NEIGHBORS     = {NUM_NEIGHBORS!r}")

# 3) initialize clients
from openai import OpenAI
from google.cloud import aiplatform

openai_client = OpenAI(api_key=API_KEY)
aiplatform.init(project=PROJECT_ID, location=LOCATION)
endpoint = aiplatform.MatchingEngineIndexEndpoint(
    index_endpoint_name=INDEX_ENDPOINT_ID
)

# 4) Flask app with CORS
from flask import Flask, request, jsonify
from flask_cors import CORS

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

    try:
        emb_resp = openai_client.embeddings.create(
            model="text-embedding-3-small",
            input=[question]
        )
        query_vec = emb_resp.data[0].embedding
    except Exception:
        logging.exception("Embedding error")
        return jsonify(error="Failed to embed query"), 500

    try:
        search_result = endpoint.find_neighbors(
            deployed_index_id=DEPLOYED_INDEX_ID,
            queries=[query_vec],
            num_neighbors=NUM_NEIGHBORS
        )
        contexts = [
            json.loads(n.datapoint.datapoint_struct["data"])["text"]
            for n in search_result[0].neighbors
        ]
    except Exception:
        logging.exception("Vector search error")
        return jsonify(error="Vector search failed"), 500

    messages = [
        {"role": "system", "content": "You are an assistant about the UAW-Stellantis contract."},
        {"role": "user",   "content": f"Context:\n---\n{chr(10).join(contexts)}\n\nQuestion: {question}\nAnswer:"}
    ]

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
