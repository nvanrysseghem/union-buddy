# Recreate the fixed version of chatbot_backend_with_cors.py after kernel reset
fixed_backend_path = "/mnt/data/chatbot_backend_with_cors_fixed.py"

fixed_code = """\
import os
import json
import requests
import google.auth
import google.auth.transport.requests
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

_openai_client = None

VECTOR_SEARCH_ENDPOINT = os.environ.get("VECTOR_SEARCH_ENDPOINT")
OPENAI_EMBED_MODEL = "text-embedding-3-small"
OPENAI_CHAT_MODEL = "gpt-4o"


def get_openai_client():
    global _openai_client
    if _openai_client is None:
        try:
            from openai import OpenAI
            key = os.environ.get("OPENAI_API_KEY")
            if not key:
                raise RuntimeError("OPENAI_API_KEY not set")
            _openai_client = OpenAI(api_key=key)
        except Exception as e:
            app.logger.error("Failed to init OpenAI client", exc_info=e)
            _openai_client = None
    return _openai_client


def embed_text(text: str):
    client = get_openai_client()
    if client is None:
        raise RuntimeError("Embedding client unavailable")
    resp = client.embeddings.create(model=OPENAI_EMBED_MODEL, input=[text])
    return resp.data[0].embedding


def get_google_auth_token():
    credentials, _ = google.auth.default()
    credentials.refresh(google.auth.transport.requests.Request())
    return credentials.token


def find_similar_contexts(vec):
    if not VECTOR_SEARCH_ENDPOINT:
        raise RuntimeError("VECTOR_SEARCH_ENDPOINT not set")

    token = get_google_auth_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }

    payload = {
        "deployedIndexId": os.environ.get("DEPLOYED_INDEX_ID"),
        "queries": [{
            "datapoint": {"featureVector": vec},
            "neighborCount": 5
        }]
    }

    try:
        response = requests.post(VECTOR_SEARCH_ENDPOINT, headers=headers, data=json.dumps(payload))
        response.raise_for_status()
        matches = response.json().get("nearestNeighbors", [])[0].get("neighbors", [])
        return [n["datapoint"]["datapointPayload"]["text"]
                for n in matches if "text" in n["datapoint"].get("datapointPayload", {})]
    except Exception as e:
        app.logger.error("Vertex search failed", exc_info=e)
        raise


def generate_completion(question: str, contexts: list[str]):
    client = get_openai_client()
    if client is None:
        raise RuntimeError("Completion client unavailable")

    prompt = "\\n\\n".join(contexts) + f"\\n\\nQ: {question}\\nA:"

    try:
        resp = client.chat.completions.create(
            model=OPENAI_CHAT_MODEL,
            messages=[{"role": "user", "content": prompt}]
        )
        return resp.choices[0].message.content
    except Exception as e:
        app.logger.error("Completion failed", exc_info=e)
        raise


@app.route("/health", methods=["GET"])
def health():
    return jsonify(status="ok"), 200


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    question = data.get("message")
    if not question:
        return jsonify(error="No message provided"), 400

    try:
        vec = embed_text(question)
    except Exception:
        return jsonify(error="Embedding service error"), 502

    try:
        contexts = find_similar_contexts(vec)
    except Exception:
        return jsonify(error="Context lookup error"), 502

    try:
        answer = generate_completion(question, contexts)
    except Exception:
        return jsonify(error="Completion service error"), 502

    return jsonify(answer=answer), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
"""

with open(fixed_backend_path, "w") as f:
    f.write(fixed_code)

fixed_backend_path
