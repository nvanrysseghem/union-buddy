from flask import Flask, request, jsonify
from flask_cors import CORS
import os
from openai import OpenAI
from google.cloud import aiplatform

app = Flask(__name__)
CORS(app)

# Environment variables
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
PROJECT_ID = os.getenv("PROJECT_ID", "animated-spider-427401-f6")
LOCATION = os.getenv("LOCATION", "us-central1")
INDEX_ENDPOINT_ID = os.getenv("INDEX_ENDPOINT_ID")
DEPLOYED_INDEX_ID = os.getenv("DEPLOYED_INDEX_ID")
NUM_NEIGHBORS = int(os.getenv("NUM_NEIGHBORS", 5))

client = OpenAI(api_key=OPENAI_API_KEY)

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})

@app.route("/chat", methods=["POST"])
def chat():
    try:
        user_message = request.json.get("message")
        if not user_message:
            return jsonify({"response": "No message provided"}), 400

        embedding = generate_embedding(user_message)
        if not embedding:
            return jsonify({"response": "Embedding generation failed."}), 500

        similar_chunks = find_similar_chunks(embedding)
        if not similar_chunks:
            return jsonify({"response": "No similar content found."}), 404

        context = "\n---\n".join(chunk["text"] for chunk in similar_chunks)
        prompt = f"""You are a helpful assistant trained to answer questions about the UAW-Stellantis contract.

Based on the following contract excerpts, answer the question clearly and accurately.

{context}

Question: {user_message}
Answer:"""

        response_text = generate_response(prompt)
        return jsonify({"response": response_text})

    except Exception as e:
        print(f"Unhandled error: {e}")
        return jsonify({"response": f"Internal error: {str(e)}"}), 500

def generate_embedding(text):
    try:
        response = client.embeddings.create(
            input=text,
            model="text-embedding-3-small"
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

def generate_response(prompt):
    try:
        chat_response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": "You are a helpful assistant that provides accurate information."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=500
        )
        return chat_response.choices[0].message.content.strip()
    except Exception as e:
        print("OpenAI response generation error:", e)
        return "Sorry, there was an issue generating a response."

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
