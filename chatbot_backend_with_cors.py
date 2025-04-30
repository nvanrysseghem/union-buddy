import os
from flask import Flask, request, jsonify
from flask_cors import CORS

# Only import heavy clients inside functions so they don't fail at import-time
# from openai import OpenAI, OpenAIError
# from google.cloud import aiplatform
# from google.api_core import exceptions as google_exceptions

app = Flask(__name__)
CORS(app)

# Lazy-loaded clients
_openai_client = None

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
    # replace with your actual embedding call
    resp = client.embeddings.create(model="your-embed-model", input=[text])
    return resp["data"][0]["embedding"]

def find_similar_contexts(vec):
    # Example stub: replace with your Vertex AI or other vector-search call
    # You could lazy-init your aiplatform client here in the same pattern
    # and wrap in try/except.
    return ["context1", "context2"]

def generate_completion(question: str, contexts: list[str]):
    client = get_openai_client()
    if client is None:
        raise RuntimeError("Completion client unavailable")
    prompt = "\n\n".join(contexts) + "\n\nQ: " + question + "\nA:"
    try:
        resp = client.chat.completions.create(
            model="your-chat-model",
            messages=[{"role":"user","content":prompt}],
        )
        return resp.choices[0].message.content
    except Exception as e:
        app.logger.error("Completion failed", exc_info=e)
        raise

@app.route("/health", methods=["GET"])
def health():
    # Bare minimum health-check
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
    # Local dev: respect PORT env var or default to 8080
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
