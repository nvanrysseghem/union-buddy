#!/usr/bin/env python3

import os
import sys
import json
import logging
from typing import List, Optional, Dict, Any

from flask import Flask, request, jsonify
from flask_cors import CORS
from openai import OpenAI, OpenAIError
from google.cloud import aiplatform
from google.api_core import exceptions as google_exceptions

# --- Configuration ---

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
numeric_level = getattr(logging, LOG_LEVEL, logging.INFO)
logging.basicConfig(
    level=numeric_level,
    format='[%(levelname)s] %(asctime)s %(name)s: %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
)
logger = logging.getLogger(__name__)

def load_env_vars() -> Dict[str, Any]:
    cfg = {
        "API_KEY": os.getenv("OPENAI_API_KEY"),
        "PROJECT_ID": os.getenv("PROJECT_ID"),
        "LOCATION": os.getenv("LOCATION", os.getenv("REGION", "us-central1")),
        "INDEX_ENDPOINT_NAME": os.getenv("INDEX_ENDPOINT_NAME"),
        "DEPLOYED_INDEX_ID": os.getenv("DEPLOYED_INDEX_ID"),
        "NUM_NEIGHBORS": int(os.getenv("NUM_NEIGHBORS", "5")),
        "EMBEDDING_MODEL": os.getenv("EMBEDDING_MODEL", "text-embedding-3-small"),
        "CHAT_MODEL": os.getenv("CHAT_MODEL", "gpt-3.5-turbo"),
        "SYSTEM_PROMPT": os.getenv("SYSTEM_PROMPT", "You are an assistant about the UAW-Stellantis contract."),
        "MAX_TOKENS": int(os.getenv("MAX_TOKENS", "500")),
        "TEMPERATURE": float(os.getenv("TEMPERATURE", "0.0")),
        "PORT": int(os.getenv("PORT", "8080")),
    }
    missing = [k for k in ["API_KEY","PROJECT_ID","INDEX_ENDPOINT_NAME","DEPLOYED_INDEX_ID"] if not cfg.get(k)]
    if missing:
        logger.error(f"Missing required environment variables: {missing}")
        sys.exit(1)
    logger.info("Configuration loaded successfully.")
    logger.debug(f"Project {cfg['PROJECT_ID']} @ {cfg['LOCATION']}")
    return cfg

config = load_env_vars()

# --- Clients ---

try:
    openai_client = OpenAI(api_key=config["API_KEY"])
    logger.info("OpenAI client initialized.")
except Exception as e:
    logger.error(f"OpenAI init failed: {e}")
    sys.exit(1)

try:
    aiplatform.init(project=config["PROJECT_ID"], location=config["LOCATION"])
    endpoint = aiplatform.MatchingEngineIndexEndpoint(
        index_endpoint_name=config["INDEX_ENDPOINT_NAME"]
    )
    logger.info("Vertex AI Matching Engine endpoint initialized.")
except Exception as e:
    logger.error(f"Vertex AI init failed: {e}")
    sys.exit(1)

# --- Core Logic ---

def get_embedding(text: str) -> Optional[List[float]]:
    try:
        emb = openai_client.embeddings.create(
            model=config["EMBEDDING_MODEL"],
            input=text
        )
        return emb.data[0].embedding
    except OpenAIError as e:
        logger.error(f"Embedding error: {e}")
    except Exception:
        logger.exception("Unexpected embedding error")
    return None

def find_similar_contexts(vector: List[float]) -> Optional[List[str]]:
    """Run a vector-search and return the raw 'text' fields from each neighbor."""
    try:
        resp = endpoint.find_neighbors(
            deployed_index_id=config["DEPLOYED_INDEX_ID"],
            queries=[vector],
            num_neighbors=config["NUM_NEIGHBORS"]
        )
        logger.info(f"find_neighbors response type: {type(resp)}")
        logger.info(f"find_neighbors response value: {resp!r}")
        if not resp:
            logger.warning("find_neighbors returned an empty response.")
            return []
        
        logger.info(f"find_neighbors resp[0] type: {type(resp[0])}")
        logger.info(f"find_neighbors resp[0] value: {resp[0]!r}")

        contexts: List[str] = []
        for neighbor in resp[0].neighbors:
            try:
                if hasattr(neighbor, 'datapoint') and neighbor.datapoint and hasattr(neighbor.datapoint, 'datapoint_id'): 
                    logger.info(f"Processing neighbor ID: {neighbor.datapoint.datapoint_id}")
                    data_str = neighbor.datapoint.datapoint_struct.get("data", "{}")
                    data = json.loads(data_str)
                    text = data.get("text", "")
                    if text:
                        contexts.append(text)
                else:
                    logger.warning(f"Neighbor object lacks expected datapoint structure: {neighbor!r}")
            except Exception as e:
                logger.warning(f"Error processing neighbor payload {neighbor!r}: {e}")
        return contexts
    except (google_exceptions.GoogleAPIError, google_exceptions.RetryError) as e:
        logger.error(f"Vector search API error: {e}")
    except Exception:
        logger.exception("Unexpected error during vector search")
    return None

def generate_completion(question: str, contexts: List[str]) -> Optional[str]:
    ctx = "\n\n".join(contexts)
    prompt = (
        f"Context:\n---\n{ctx}\n\n---\n\n"
        f"Question: {question}\nAnswer:"
    )
    try:
        chat = openai_client.chat.completions.create(
            model=config["CHAT_MODEL"],
            messages=[
                {"role":"system","content":config["SYSTEM_PROMPT"]},
                {"role":"user","content":prompt}
            ],
            temperature=config["TEMPERATURE"],
            max_tokens=config["MAX_TOKENS"]
        )
        return chat.choices[0].message.content.strip()
    except OpenAIError as e:
        logger.error(f"Chat completion error: {e}")
    except Exception:
        logger.exception("Unexpected error during chat completion")
    return None

# --- Flask App ---

app = Flask(__name__)
CORS(app)

@app.route("/health", methods=["GET"])
def health():
    return jsonify(status="ok")

@app.route("/chat", methods=["POST"])
def chat():
    logger.debug("ENTER /chat")
    payload = request.get_json(silent=True) or {}
    question = payload.get("message")
    if not question:
        return jsonify(error="No message provided"), 400

    logger.info(f"Received chat request: {question!r}")
    vec = get_embedding(question)
    if vec is None:
        return jsonify(error="Embedding failed"), 500

    contexts = find_similar_contexts(vec)
    if contexts is None:
        logger.warning("No contexts found; proceeding without any.")
        contexts = []
    logger.debug(f"{len(contexts)} context chunks")

    answer = generate_completion(question, contexts)
    if answer is None:
        return jsonify(error="Completion failed"), 500

    logger.info("Reply generated successfully")
    return jsonify(answer=answer)

if __name__ == "__main__":
    logger.info(f"Starting app on 0.0.0.0:{config['PORT']}")
    app.run(host="0.0.0.0", port=config["PORT"], debug=False)
