#!/usr/bin/env python3
import os
import sys
import json
import logging
from dotenv import load_dotenv

# Load .env if present
load_dotenv()

# ——————————————————————————————————————————————
# 1) Configure logging (INFO by default)
# ——————————————————————————————————————————————
logger = logging.getLogger(__name__)
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format='[%(levelname)s] %(asctime)s %(name)s: %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
)

# ——————————————————————————————————————————————
# 2) Load your OpenAI API key from env var only
# ——————————————————————————————————————————————
API_KEY = os.getenv("OPENAI_API_KEY")
logger.info(f"OPENAI_API_KEY is {'set' if API_KEY else 'NOT set'}")
if not API_KEY:
    logger.error("❌ OPENAI_API_KEY missing. Exiting.")
    sys.exit(1)

# ——————————————————————————————————————————————
# 3) Load & validate other config
# ——————————————————————————————————————————————
PROJECT_ID        = os.getenv("PROJECT_ID")
LOCATION          = os.getenv("LOCATION", "us-central1")
INDEX_ENDPOINT_ID = os.getenv("INDEX_ENDPOINT_ID")
DEPLOYED_INDEX_ID = os.getenv("DEPLOYED_INDEX_ID")
NUM_NEIGHBORS     = int(os.getenv("NUM_NEIGHBORS", "5"))

missing = [k for k in ("PROJECT_ID","INDEX_ENDPOINT_ID","DEPLOYED_INDEX_ID") 
           if not globals()[k]]
if missing:
    logger.error(f"Missing required config: {missing}")
    sys.exit(1)

# ——————————————————————————————————————————————
# 4) Initialize OpenAI & Vertex AI clients
# ——————————————————————————————————————————————
from openai import OpenAI
from google.cloud import aiplatform

openai_client = OpenAI(api_key=API_KEY)
aiplatform.init(project=PROJECT_ID, location=LOCATION)

endpoint_name = (
    f"projects/{PROJECT_ID}/locations/{LOCATION}"
    f"/indexEndpoints/{INDEX_ENDPOINT_ID}"
)
endpoint = aiplatform.MatchingEngineIndexEndpoint(
    index_endpoint_name=endpoint_name
)

# ——————————————————————————————————————————————
# 5) Flask app with CORS
# ——————————————————————————————————————————————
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
        idx_name = (
            f"projects/{PROJECT_ID}/locations/{LOCATION}"
            f"/indexes/{DEPLOYED_INDEX_ID}"
        )
        resp = endpoint.find_neighbors(
            deployed_index_id=idx_name,
            queries=[vec],
            num_neighbors=NUM_NEIGHBORS
        )
        contexts = [
            json.loads(n.datapoint.datapoint_struct.get("data","{}")).get("text","")
            for n in resp[0].neighbors
        ]
    except Exception:
        logger.exception("Vector search error")
        return jsonify(error="Vector search failed"), 500

    # Chat completion
    system = "You are an assistant about the UAW-Stellantis contract."
    user_prompt = (
        "Context:\n---\n" +
        "\n\n".join(contexts) +
        f"\n\nQuestion: {question}\nAnswer:"
    )
    try:
        chat = openai_client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role":"system","content":system},
                {"role":"user","content":user_prompt}
            ],
            temperature=0.0,
            max_tokens=500
        )
        answer = chat.choices[0].message.content.strip()
    except Exception:
        logger.exception("Chat completion error")
        return jsonify(error="Completion failed"), 500

    return jsonify(answer=answer)

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    app.run(host="0.0.0.0", port=port)
