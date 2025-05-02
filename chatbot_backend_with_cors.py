import os
import json
import requests
import google.auth
import google.auth.transport.requests
from flask import Flask, request, jsonify
from flask_cors import CORS
from openai import OpenAI

app = Flask(__name__)
CORS(app)

# Initialize OpenAI client correctly
client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])

# Read environment variables
VECTOR_SEARCH_ENDPOINT = os.environ.get("VECTOR_SEARCH_ENDPOINT")
PROJECT_ID = os.environ.get("PROJECT_ID")
REGION = os.environ.get("REGION")
INDEX_ID = os.environ.get("INDEX_ID")

# Token request session
credentials, _ = google.auth.default()
authed_session = google.auth.transport.requests.AuthorizedSession(credentials)

@app.route("/")
def health_check():
    return jsonify(status="ok"), 200

@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json()
    user_query = data.get("query", "")
    if not user_query:
        return jsonify({"error": "No query provided"}), 400

    # Step 1: Embed the user query
    try:
        embedding_response = client.embeddings.create(
            model="text-embedding-3-small",
            input=user_query
        )
        user_embedding = embedding_response.data[0].embedding
    except Exception as e:
        return jsonify({"error": f"Embedding service error: {str(e)}"}), 500

    # Step 2: Query Vertex AI Vector Search
    try:
        index_endpoint = f"{VECTOR_SEARCH_ENDPOINT}/projects/{PROJECT_ID}/locations/{REGION}/indexes/{INDEX_ID}:query"
        payload = {
            "query": {
                "embedding": user_embedding,
                "top_k": 5,
                "neighbor_count": 5
            }
        }

        headers = {
            "Content-Type": "application/json"
        }

        response = authed_session.post(index_endpoint, headers=headers, json=payload)
        response.raise_for_status()
        search_results = response.json()
    except Exception as e:
        return jsonify({"error": f"Vector Search error: {str(e)}"}), 500

    # Step 3: Generate the answer
    try:
        context_chunks = []
        for neighbor in search_results.get("neighbors", []):
            for datapoint in neighbor.get("datapoints", []):
                context_chunks.append(datapoint.get("datapoint", {}).get("context", ""))

        context = "\n\n".join(context_chunks)
        prompt = f"Answer the question using the following contract excerpts:\n{context}\n\nQuestion: {user_query}"

        chat_response = client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "You are a helpful contract assistant."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )

        answer = chat_response.choices[0].message.content
    except Exception as e:
        return jsonify({"error": f"OpenAI chat error: {str(e)}"}), 500

    return jsonify(answer=answer), 200

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
