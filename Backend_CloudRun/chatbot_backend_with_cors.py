import os
import json
from flask import Flask, request, jsonify
from flask_cors import CORS
from openai import OpenAI

# Initialize Flask and CORS
app = Flask(__name__)
CORS(app)

# Initialize OpenAI client
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Environment settings
PROJECT_ID = "animated-spider-427401-f6"
LOCATION = "us-central1"
INDEX_ENDPOINT_ID = os.getenv("INDEX_ENDPOINT_ID")

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})

@app.route("/chat", methods=["POST"])
def chat():
    try:
        data = request.get_json()
        user_message = data.get("message", "")

        if not user_message:
            return jsonify({"response": "Missing 'message' field in request."}), 400

        system_prompt = "You are a helpful assistant that answers questions about the UAW-Stellantis contract."
        user_prompt = f"Question: {user_message}\nAnswer:"

        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.7,
            max_tokens=500,
        )

        answer = response.choices[0].message.content.strip()
        return jsonify({"response": answer})

    except Exception as e:
        print("Chat endpoint error:", str(e))
        return jsonify({"response": f"Internal error: {str(e)}"}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
