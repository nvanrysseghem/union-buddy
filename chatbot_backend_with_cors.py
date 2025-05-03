import os
from flask import Flask, request, jsonify
from flask_cors import CORS
import google.auth
import google.auth.transport.requests
import requests
import openai

app = Flask(__name__)
CORS(app)

# Environment variables
PROJECT_ID = os.environ.get("PROJECT_ID")
REGION = os.environ.get("REGION")
INDEX_ID = os.environ.get("INDEX_ID")
INDEX_ENDPOINT = os.environ.get("INDEX_ENDPOINT")
VECTOR_SEARCH_ENDPOINT = os.environ.get("VECTOR_SEARCH_ENDPOINT")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")

# Debug logging
print("=== Environment Variables ===")
print(f"PROJECT_ID: {PROJECT_ID}")
print(f"REGION: {REGION}")
print(f"INDEX_ID: {INDEX_ID}")
print(f"INDEX_ENDPOINT: {INDEX_ENDPOINT}")
print(f"VECTOR_SEARCH_ENDPOINT: {VECTOR_SEARCH_ENDPOINT}")
print("===========================")

missing_vars = [k for k, v in {
    "PROJECT_ID": PROJECT_ID,
    "REGION": REGION,
    "INDEX_ID": INDEX_ID,
    "INDEX_ENDPOINT": INDEX_ENDPOINT,
    "VECTOR_SEARCH_ENDPOINT": VECTOR_SEARCH_ENDPOINT,
    "OPENAI_API_KEY": OPENAI_API_KEY
}.items() if not v]

if missing_vars:
    raise EnvironmentError(f"Missing required environment variables: {', '.join(missing_vars)}")

# Google Auth
credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
credentials.refresh(google.auth.transport.requests.Request())
token = credentials.token

# Embedding function
def embed_text(text):
    openai.api_key = OPENAI_API_KEY
    response = openai.embeddings.create(
        model="text-embedding-3-small",
        input=text
    )
    return response.data[0].embedding

# Answer generation from neighbors
def generate_answer(question, neighbors):
    context = "\n\n".join(
        neighbor.get("datapoint", {}).get("restricts", [{}])[0].get("allow", [""])[0]
        for neighbor in neighbors
    )
    prompt = f"Answer the following question using the contract context below.\n\nContext:\n{context}\n\nQuestion:\n{question}"
    response = openai.chat.completions.create(
        model="gpt-4",
        messages=[{"role": "user", "content": prompt}]
    )
    return response.choices[0].message.content

@app.route("/chat", methods=["POST"])
def chat():
    try:
        user_query = request.json.get("query", "")
        if not user_query:
            return jsonify({"error": "Query not provided"}), 400

        user_vector = embed_text(user_query)

        # For Vertex AI Vector Search, the endpoint should be:
        # https://aiplatform.googleapis.com/v1
        base_url = "https://aiplatform.googleapis.com/v1"
        index_url = f"{base_url}/projects/{PROJECT_ID}/locations/{REGION}/indexEndpoints/{INDEX_ENDPOINT}:findNeighbors"

        print("DEBUG index_url:", index_url)
        print("DEBUG INDEX_ID:", INDEX_ID)

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }
        payload = {
            "deployedIndexId": INDEX_ID,
            "queries": [
                {
                    "datapoint": {
                        "datapointId": "user_query",
                        "featureVector": user_vector
                    },
                    "neighborCount": 5
                }
            ]
        }

        response = requests.post(index_url, headers=headers, json=payload)
        if response.status_code != 200:
            return jsonify({"error": "Vertex AI query failed", "details": response.text}), 500

        response_data = response.json()
        neighbors = response_data.get("nearestNeighbors", [])[0].get("neighbors", [])

        answer = generate_answer(user_query, neighbors)
        return jsonify({"answer": answer, "neighbors": neighbors})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(debug=False, port=8080, host="0.0.0.0")
