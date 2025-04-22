import os
import json
from flask import Flask, request, jsonify
from flask_cors import CORS
import openai
from google.cloud import aiplatform

app = Flask(__name__)
CORS(app)

# ── Env vars ───────────────────────────────────────────────────────────────────
openai.api_key    = os.getenv("OPENAI_API_KEY")
PROJECT_ID        = "animated-spider-427401-f6"
LOCATION          = "us-central1"
INDEX_ENDPOINT_ID = os.getenv("INDEX_ENDPOINT_ID")
DEPLOYED_INDEX_ID = os.getenv("DEPLOYED_INDEX_ID")
NUM_NEIGHBORS     = int(os.getenv("NUM_NEIGHBORS", 5))
# ────────────────────────────────────────────────────────────────────────────────

@app.route("/health", methods=["GET"])
def health():
    return jsonify(status="ok")

@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    question = data.get("message", "").strip()
    if not question:
        return jsonify(response="No message provided"), 400

    # 1) Get an embedding for the question using the new API
    emb_resp = openai.Embeddings.create(
        model="text-embedding-3-small",
        input=question
    )
    embedding = emb_resp["data"][0]["embedding"]

    # 2) Query Vertex AI Matching Engine
    aiplatform.init(project=PROJECT_ID, location=LOCATION)
    endpoint = aiplatform.MatchingEngineIndexEndpoint(
        index_endpoint_name=INDEX_ENDPOINT_ID
    )
    vs_resp = endpoint.find_neighbors(
        deployed_index_id=DEPLOYED_INDEX_ID,
        queries=[embedding],
        num_neighbors=NUM_NEIGHBORS
    )
    neighbors = vs_resp[0].neighbors

    snippets = []
    for n in neighbors:
        try:
            payload = json.loads(n.datapoint.datapoint_struct["data"])
            snippets.append(payload.get("content", ""))
        except Exception:
            continue

    context = "\n---\n".join(snippets)

    # 3) Call ChatCompletion
    system_prompt = (
        "You are a helpful assistant trained to answer questions "
        "about the UAW-Stellantis contract."
    )
    user_prompt = f"{context}\n\nQuestion: {question}\nAnswer:"
    chat_resp = openai.ChatCompletion.create(
        model="gpt-3.5-turbo",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt}
        ],
        temperature=0.7,
        max_tokens=500
    )
    answer = chat_resp.choices[0].message.content.strip()
    return jsonify(response=answer)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
