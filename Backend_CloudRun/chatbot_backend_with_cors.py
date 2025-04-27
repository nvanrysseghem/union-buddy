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

# Configure logging
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
numeric_level = getattr(logging, LOG_LEVEL, logging.INFO)
logging.basicConfig(
    level=numeric_level,
    format='[%(levelname)s] %(asctime)s %(name)s: %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
)
logger = logging.getLogger(__name__)

# Load and validate environment variables
def load_env_vars() -> Dict[str, Any]:
    config = {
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

    required_vars = ["API_KEY", "PROJECT_ID", "INDEX_ENDPOINT_NAME", "DEPLOYED_INDEX_ID"]
    missing = [k for k in required_vars if not config.get(k)]
    if missing:
        logger.error(f"Missing required environment variables: {missing}")
        sys.exit(1)

    logger.info("Configuration loaded successfully.")
    logger.debug(f"Project ID: {config['PROJECT_ID']}, Location: {config['LOCATION']}")
    return config

config = load_env_vars()

# --- Initialize Clients ---

try:
    openai_client = OpenAI(api_key=config["API_KEY"])
    logger.info("OpenAI client initialized.")
except Exception as e:
    logger.error(f"Failed to initialize OpenAI client: {e}")
    sys.exit(1)

try:
    aiplatform.init(project=config["PROJECT_ID"], location=config["LOCATION"])
    endpoint = aiplatform.MatchingEngineIndexEndpoint(
        index_endpoint_name=config["INDEX_ENDPOINT_NAME"]
    )
    logger.info("Vertex AI client and Matching Engine endpoint initialized.")
except Exception as e:
    logger.error(f"Failed to initialize Vertex AI client or endpoint: {e}")
    sys.exit(1)

# --- Core Logic Functions ---

def get_embedding(text: str) -> Optional[List[float]]:
    """Generates embedding for the given text using OpenAI."""
    try:
        emb = openai_client.embeddings.create(
            model=config["EMBEDDING_MODEL"],
            input=text
        )
        return emb.data[0].embedding
    except OpenAIError as e:
        logger.error(f"OpenAI embedding error: {e}")
    except Exception as e:
        logger.exception(f"Unexpected error during embedding: {e}")
    return None

def find_similar_contexts(vector: List[float]) -> Optional[List[str]]:
    """Finds similar contexts using Vertex AI Matching Engine."""
    try:
        resp = endpoint.find_neighbors(
            deployed_index_id=config["DEPLOYED_INDEX_ID"],
            queries=[vector],
            num_neighbors=config["NUM_NEIGHBORS"]
        )
        contexts: List[str] = []

        # The API returns a list-of-lists: resp[0] is itself the list of neighbor objects.
        # Fallback if resp[0] ever has a .neighbors attribute.
        if isinstance(resp[0], list):
            neighbors = resp[0]
        else:
            neighbors = getattr(resp[0], "neighbors", [])

        for neighbor in neighbors:
            try:
                data_str = neighbor.datapoint.datapoint_struct.get("data", "{}")
                data_dict = json.loads(data_str)
                text = data_dict.get("text", "")
                if text:
                    contexts.append(text)
            except (json.JSONDecodeError, AttributeError, TypeError) as e:
                logger.warning(f"Could not parse neighbor data: {neighbor}. Error: {e}")
        return contexts
    except (google_exceptions.GoogleAPIError, google_exceptions.RetryError) as e:
        logger.error(f"Vertex AI vector search error: {e}")
    except Exception as e:
        logger.exception(f"Unexpected error during vector search: {e}")
    return None

def generate_completion(question: str, contexts: List[str]) -> Optional[str]:
    """Generates a completion based on the question and contexts using OpenAI."""
    context_string = "\n\n".join(contexts)
    user_prompt = (
        f"Context:\n---\n{context_string}\n\n---"
        f"\n\nQuestion: {question}\nAnswer:"
    )

    try:
        chat_resp = openai_client.chat.completions.create(
            model=config["CHAT_MODEL"],
            messages=[
                {"role": "system", "content": config["SYSTEM_PROMPT"]},
                {"role": "user", "content": user_prompt}
            ],
            temperature=config["TEMPERATURE"],
            max_tokens=config["MAX_TOKENS"]
        )
        return chat_resp.choices[0].message.content.strip()
    except OpenAIError as e:
        logger.error(f"OpenAI chat completion error: {e}")
    except Exception as e:
        logger.exception(f"Unexpected error during chat completion: {e}")
    return None

# --- Flask App ---

app = Flask(__name__)
CORS(app)

@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint."""
    return jsonify(status="ok")

@app.route("/chat", methods=["POST"])
def chat():
    """Handles chat requests: embeds question, finds context, generates answer."""
    payload = request.get_json(silent=True) or {}
    question = payload.get("message")

    if not question:
        logger.warning("Chat request received without a message.")
        return jsonify(error="No message provided"), 400

    logger.info(f"Received chat request: '{question[:50]}...'")

    vector = get_embedding(question)
    if vector is None:
        return jsonify(error="Failed to generate text embedding"), 500

    contexts = find_similar_contexts(vector)
    if contexts is None:
        logger.warning("Vector search failed or returned no contexts. Proceeding without context.")
        contexts = []

    logger.debug(f"Found {len(contexts)} contexts.")

    answer = generate_completion(question, contexts)
    if answer is None:
        return jsonify(error="Failed to generate chat completion"), 500

    logger.info("Successfully generated chat response.")
    return jsonify(answer=answer)

# --- Run App ---

if __name__ == "__main__":
    logger.info(f"Starting Flask server on port {config['PORT']}")
    app.run(host="0.0.0.0", port=config['PORT'], debug=False)
