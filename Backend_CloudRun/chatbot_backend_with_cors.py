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
    format="[%(asctime)s] [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

# Load configuration from environment variables
config = {
    "OPENAI_API_KEY": os.getenv("OPENAI_API_KEY"),
    "PROJECT_ID": os.getenv("PROJECT_ID"),
    "REGION": os.getenv("REGION"),
    "INDEX_ENDPOINT_ID": os.getenv("INDEX_ENDPOINT_ID"),
    "DEPLOYED_INDEX_ID": os.getenv("DEPLOYED_INDEX_ID"),
    "INDEX_ENDPOINT_NAME": os.getenv("INDEX_ENDPOINT_NAME"),
    "SYSTEM_PROMPT": os.getenv("SYSTEM_PROMPT"),
    "NUM_NEIGHBORS": int(os.getenv("NUM_NEIGHBORS", "5"))
}

# Initialize Flask app
app = Flask(__name__)
CORS(app)

# Initialize OpenAI client
openai_client = OpenAI(api_key=config["OPENAI_API_KEY"])

# Initialize Vertex AI Matching Engine
aiplatform.init(project=config["PROJECT_ID"], location=config["REGION"])
endpoint = aiplatform.MatchingEngineIndexEndpoint(
    endpoint_name=config["INDEX_ENDPOINT_NAME"]
)


def find_similar_contexts(vector: List[float]) -> Optional[List[str]]:
    """Finds similar contexts using Vertex AI Matching Engine."""
    try:
        # Perform vector search - resp is List[List[Match]] when you query one vector
        resp = endpoint.find_neighbors(
            deployed_index_id=config["DEPLOYED_INDEX_ID"],
            queries=[vector],
            num_neighbors=config["NUM_NEIGHBORS"]
        )
        contexts = []
        # resp[0] is already a list of neighbor objects
        for neighbor in resp[0]:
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


@app.route('/chat', methods=['POST'])
def chat():
    data = request.json
    user_query = data.get('message')
    logger.info(f"Received chat request: '{user_query}'")

    # Embed the user query
    try:
        embed_resp = openai_client.embeddings.create(
            model="text-embedding-ada-002",
            input=user_query
        )
        query_vector = embed_resp['data'][0]['embedding']
    except OpenAIError as e:
        logger.error(f"OpenAI embedding error: {e}")
        return jsonify({'error': 'Embedding failed.'}), 500

    # Find similar contexts via Matching Engine
    contexts = find_similar_contexts(query_vector)
    if not contexts:
        logger.warning("Vector search failed or returned no contexts. Proceeding without context.")
        contexts = []

    # Build system prompt with contexts
    system_prompt = config["SYSTEM_PROMPT"]
    for ctx in contexts:
        system_prompt += f"\n\n{ctx}"

    # Call OpenAI chat completion
    try:
        chat_resp = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_query}
            ],
            temperature=0.2
        )
        answer = chat_resp.choices[0].message.content
    except OpenAIError as e:
        logger.error(f"OpenAI chat completion error: {e}")
        return jsonify({'error': 'Chat completion failed.'}), 500

    logger.info("Successfully generated chat response.")
    return jsonify({'answer': answer})


@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'healthy'})


if __name__ == '__main__':
    port = int(os.getenv('PORT', 8080))
    app.run(host='0.0.0.0', port=port)
