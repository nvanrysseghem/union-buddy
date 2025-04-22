from flask import Flask, request, jsonify
from flask_cors import CORS
import os
import json
import requests
from google.cloud import aiplatform

app = Flask(__name__)
CORS(app)

# === Configuration ===
HF_API_TOKEN = os.getenv("HF_API_TOKEN")
HF_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
HF_GENERATION_MODEL = "mistralai/Mixtral-8x7B-Instruct-v0.1"
HF_API_URL = f"https://api-inference.huggingface.co/pipeline/feature-extraction/{HF_EMBEDDING_MODEL}"
HF_GENERATION_URL = f"https://api-inference.huggingface.co/models/{HF_GENERATION_MODEL}"

PROJECT_ID = "animated-spider-427401-f6"
LOCATION = "us-central1"
INDEX_ENDPOINT_ID = os.getenv("INDEX_ENDPOINT_ID")  # Full resource name
DEPLOYED_INDEX_ID = os.getenv("DEPLOYED_INDEX_ID")  # ID of deployed index
NUM_NEIGHBORS = 5
# =====================

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})

@app.route("/chat", methods=["POST"])
def chat():
    try:
        user_message = request.json.get("message")
        if not user_message:
            return jsonify({"response": "No message provided"}), 400

        # Step 1: Generate embedding from user's question
        embedding = generate_embedding(user_message)
        if not embedding:
            return jsonify({"response": "Internal error: Embedding error"}), 500

        # Step 2: Search for similar chunks
        similar_chunks = find_similar_chunks(embedding)
        if not similar_chunks:
            return jsonify({"response": "Internal error: No similar content found"}), 500

        # Step 3: Generate a natural language response
        context = "\n---\n".join(chunk.get("content") for chunk in similar_chunks)
        prompt = f"""You are a helpful assistant trained to answer questions about the UAW-Stellantis contract.

Based on the following contract excerpts, answer the question accurately and clearly:

{context}

Question: {user_message}
Answer:"""

        response_text = generate_response(prompt)
        return jsonify({"response": response_text})

    except Exception as e:
        print("Unhandled error:", e)
        return jsonify({"response": f"Internal error: {str(e)}"}), 500

def generate_embedding(text):
    try:
        response = requests.post(
            HF_API_URL,
            headers={"Authorization": f"Bearer {HF_API_TOKEN}"},
            json={"inputs": text}
        )
        response.raise_for_status()
        embedding = response.json()
        return embedding[0] if isinstance(embedding, list) else None
    except Exception as e:
        print("Embedding error:", e)
        return None

def find_similar_chunks(embedding):
    try:
        aiplatform.init(project=PROJECT_ID, location=LOCATION)
        endpoint = aiplatform.MatchingEngineIndexEndpoint(index_endpoint_name=INDEX_ENDPOINT_ID)

        response = endpoint.find_neighbors(
            deployed_index_id=DEPLOYED_INDEX_ID,
            queries=[embedding],
            num_neighbors=NUM_NEIGHBORS
        )

        neighbors = response[0].neighbors
        chunks = [json.loads(n.datapoint.datapoint_struct["data"]) for n in neighbors]
        return chunks

    except Exception as e:
        print("Vector search error:", e)
        return []

def generate_response(prompt):
    try:
        response = requests.post(
            HF_GENERATION_URL,
            headers={"Authorization": f"Bearer {HF_API_TOKEN}"},
            json={
                "inputs": prompt,
                "parameters": {
                    "max_new_tokens": 500,
                    "temperature": 0.7
                }
            }
        )
        response.raise_for_status()
        result = response.json()
        if isinstance(result, list) and "generated_text" in result[0]:
            return result[0]["generated_text"].strip()
        else:
            return "Sorry, I couldn’t generate a response."
    except Exception as e:
        print("Generation error:", e)
        return "Sorry, something went wrong during response generation."

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
