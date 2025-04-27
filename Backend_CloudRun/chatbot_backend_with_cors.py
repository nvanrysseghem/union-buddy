#!/usr/bin/env python3
"""
Chatbot backend with CORS, using Flask, OpenAI, and Vertex AI Matching Engine.
Designed for robust error handling and flexible response parsing.
"""
import os
import json
import logging
from typing import List, Dict, Any

from flask import Flask, request, jsonify
from flask_cors import CORS

from openai import OpenAI, OpenAIError
from google.cloud import aiplatform
from google.api_core import exceptions as google_exceptions


def configure_logging():
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


logger = logging.getLogger(__name__)


def load_config() -> Dict[str, Any]:
    cfg = {
        "OPENAI_API_KEY": os.environ.get("OPENAI_API_KEY"),
        "PROJECT_ID": os.environ.get("PROJECT_ID"),
        "LOCATION": os.environ.get("LOCATION", os.environ.get("REGION", "us-central1")),
        "INDEX_ENDPOINT_NAME": os.environ.get("INDEX_ENDPOINT_NAME"),
        "DEPLOYED_INDEX_ID": os.environ.get("DEPLOYED_INDEX_ID"),
        "NUM_NEIGHBORS": int(os.environ.get("NUM_NEIGHBORS", "5")),
        "EMBEDDING_MODEL": os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small"),
        "CHAT_MODEL": os.environ.get("CHAT_MODEL", "gpt-3.5-turbo"),
        "SYSTEM_PROMPT": os.environ.get(
            "SYSTEM_PROMPT", "You are an assistant about the UAW-Stellantis contract."
        ),
        "MAX_TOKENS": int(os.environ.get("MAX_TOKENS", "500")),
        "TEMPERATURE": float(os.environ.get("TEMPERATURE", "0.0")),
    }
    missing = [
        k
        for k in ("OPENAI_API_KEY", "PROJECT_ID", "INDEX_ENDPOINT_NAME", "DEPLOYED_INDEX_ID")
        if not cfg.get(k)
    ]
    if missing:
        raise RuntimeError(f"Missing required environment variables: {missing}")
    return cfg


def init_clients(cfg: Dict[str, Any]):
    # OpenAI client
    openai_client = OpenAI(api_key=cfg["OPENAI_API_KEY"])
    # Vertex AI Matching Engine
    aiplatform.init(project=cfg["PROJECT_ID"], location=cfg["LOCATION"])
    matching_endpoint = aiplatform.MatchingEngineIndexEndpoint(
        index_endpoint_name=cfg["INDEX_ENDPOINT_NAME"]
    )
    return openai_client, matching_endpoint


def get_embedding(
    client: OpenAI, model: str, text: str
) -> List[float]:
    resp = client.embeddings.create(model=model, input=text)
    return resp.data[0].embedding


def find_similar_contexts(
    endpoint,
    deployed_index_id: str,
    vector: List[float],
    num_neighbors: int,
) -> List[str]:
    try:
        responses = endpoint.find_neighbors(
            deployed_index_id=deployed_index_id,
            queries=[vector],
            num_neighbors=num_neighbors,
        )
        if not responses:
            logger.warning("Empty find_neighbors response")
            return []

        first = responses[0]
        # pick neighbors from .neighbors, list, or dict["neighbors"]
        if hasattr(first, "neighbors"):
            neighbors = first.neighbors
        elif isinstance(first, list):
            neighbors = first
        elif isinstance(first, dict) and "neighbors" in first:
            neighbors = first["neighbors"]
        else:
            logger.warning("Unexpected neighbors format: %r", first)
            return []

        contexts: List[str] = []
        for nb in neighbors:
            dp = getattr(nb, "datapoint", None) or (nb.get("datapoint") if isinstance(nb, dict) else None)
            struct = getattr(dp, "datapoint_struct", None) or (dp.get("datapoint_struct") if isinstance(dp, dict) else None)
            data_str = struct.get("data") if struct else None
            if not data_str:
                continue
            try:
                payload = json.loads(data_str)
                text = payload.get("text", "")
                if text:
                    contexts.append(text)
            except Exception as e:
                logger.warning("Failed to parse neighbor data: %s", e)
        return contexts

    except (google_exceptions.GoogleAPIError, google_exceptions.RetryError) as e:
        logger.error("Vector search API error: %s", e)
    except Exception:
        logger.exception("Unexpected error in find_similar_contexts")
    return []


def generate_completion(
    client: OpenAI,
    model: str,
    system_prompt: str,
    question: str,
    contexts: List[str],
    temperature: float,
    max_tokens: int,
) -> str:
    ctx = "\n\n".join(contexts)
    prompt = f"Context:\n---\n{ctx}\n---\n\nQuestion: {question}\nAnswer:"
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        temperature=temperature,
        max_tokens=max_tokens,
    )
    return resp.choices[0].message.content.strip()


def create_app() -> Flask:
    configure_logging()
    cfg = load_config()
    openai_client, matching_endpoint = init_clients(cfg)

    app = Flask(__name__)
    CORS(app)

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"})

    @app.route("/chat", methods=["POST"])
    def chat():
        body = request.get_json(force=True)
        question = body.get("message")
        if not question:
            return jsonify({"error": "No message provided"}), 400
        logger.info("Received question: %s", question)

        # Embedding
        try:
            vector = get_embedding(openai_client, cfg["EMBEDDING_MODEL"], question)
        except OpenAIError as e:
            logger.error("Embedding failed: %s", e)
            return jsonify({"error": "Embedding failure"}), 500

        # Vector search
        contexts = find_similar_contexts(
            matching_endpoint,
            cfg["DEPLOYED_INDEX_ID"],
            vector,
            cfg["NUM_NEIGHBORS"],
        )
        if not contexts:
            logger.info("No contexts retrieved; proceeding with empty context")

        # Completion
        try:
            answer = generate_completion(
                openai_client,
                cfg["CHAT_MODEL"],
                cfg["SYSTEM_PROMPT"],
                question,
                contexts,
                cfg["TEMPERATURE"],
                cfg["MAX_TOKENS"],
            )
        except OpenAIError as e:
            logger.error("Completion failed: %s", e)
            return jsonify({"error": "Completion failure"}), 500

        return jsonify({"answer": answer})

    return app


if __name__ == "__main__":
    app = create_app()
    port = int(os.getenv("PORT", 8080))
    logger.info("Starting application on port %s", port)
    app.run(host="0.0.0.0", port=port)
