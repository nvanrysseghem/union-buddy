from flask import Flask, request, jsonify
from flask_cors import CORS
import os
import json
from openai import OpenAI
from google.cloud import aiplatform

# === Setup ===
app = Flask(__name__)
CORS(app)

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# === Environment-Variables ===
PROJECT_ID = os.getenv("PROJECT_ID")
LOCATION = os.getenv("LOCATION", "us-central1")
INDEX_ENDPOINT_ID = os.getenv("INDEX_ENDPOINT_ID")
DEPLOYED_INDEX_ID = os.getenv("DEPLOYED_INDEX_ID")
NUM_NEIGHBORS = int(os.getenv("NUM_NEIGHBORS", 5))

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})

@app.route("/chat", methods=["POST"])
def chat():
    try:
        user_message = request.json.get("message")
        if not user_message:
            return jsonify({"response": "No message provided"}), 400

        # Generate embedding
        embedding = get_openai_embedding(user_message)
        if not embedding:
            return jsonify({"response": "Internal error: Embedding failed"}), 500

        # Find similar contract chunks
        similar_chunks = find_similar_chunks(embedding)
        if not similar_chunks:
            return jsonify({"response": "Internal error: No relevant content found"}), 500

        # Create prompt with context
        context = "\n---\n".join(chunk["text"] for chunk in similar_chunks)
        prompt = f"""You are a helpful assistant trained to answer questions about the UAW-Stellantis contract.

Based on the following contract excerpts, answer the question accurately and clearly:

{context}

Question: {user_message}
Answer:"""

        # Generate response
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": "You answer questions about the UAW-Stellantis contract."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=500
        )
        answer = response.choices[0].message.content.strip()
        return jsonify({"response": answer})

    except Exception as e:
        print("Error in /chat:", e)
        return jsonify({"response": f"Internal error: {str(e)}"}), 500

def get_openai_embedding(text):
    try:
        response = client.embeddings.create(
            model="text-embedding-3-small",
            input=[text]
        )
        return response.data[0].embedding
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
        return [json.loads(n.datapoint.datapoint_struct["data"]) for n in neighbors]

    except Exception as e:
        print("Vector search error:", e)
        return []

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
