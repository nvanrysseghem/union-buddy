import os
import sys
import json
import traceback
from flask import Flask, request, jsonify
from flask_cors import CORS
import google.auth
import google.auth.transport.requests
import requests
import openai
from google.cloud import firestore

app = Flask(__name__)
CORS(app)

# Environment variables
PROJECT_ID = os.environ.get("PROJECT_ID")
REGION = os.environ.get("REGION")
INDEX_ID = os.environ.get("INDEX_ID", "Stellantis_Index_Deployed")  # Default to the deployed index name
INDEX_ENDPOINT = os.environ.get("INDEX_ENDPOINT")
VECTOR_SEARCH_ENDPOINT = os.environ.get("VECTOR_SEARCH_ENDPOINT")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-large")  # Use large model for 3072 dimensions
EXPECTED_DIMENSIONS = 3072  # Expected dimensions for the Vector Search index

# Initialize Firestore client
db = firestore.Client()

# Log environment variables at startup (excluding sensitive data)
print("=== Environment Variables ===", file=sys.stderr)
print(f"PROJECT_ID: {PROJECT_ID}", file=sys.stderr)
print(f"REGION: {REGION}", file=sys.stderr)
print(f"INDEX_ID: {INDEX_ID}", file=sys.stderr)
print(f"INDEX_ENDPOINT: {INDEX_ENDPOINT}", file=sys.stderr)
print(f"VECTOR_SEARCH_ENDPOINT: {VECTOR_SEARCH_ENDPOINT}", file=sys.stderr)
print(f"OPENAI_API_KEY: {'*' * 10 if OPENAI_API_KEY else 'None'}", file=sys.stderr)
print(f"EMBEDDING_MODEL: {EMBEDDING_MODEL}", file=sys.stderr)
print(f"EXPECTED_DIMENSIONS: {EXPECTED_DIMENSIONS}", file=sys.stderr)
print("===========================", file=sys.stderr)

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
try:
    credentials, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    auth_request = google.auth.transport.requests.Request()
    credentials.refresh(auth_request)
    token = credentials.token
    print(f"Successfully authenticated with token: {token[:20]}...", file=sys.stderr)
except Exception as e:
    print(f"Error during authentication: {str(e)}", file=sys.stderr)
    print(traceback.format_exc(), file=sys.stderr)
    raise

# Embedding function
def embed_text(text):
    openai.api_key = OPENAI_API_KEY
    print(f"Embedding text: {text[:50]}...", file=sys.stderr)
    try:
        response = openai.embeddings.create(
            model=EMBEDDING_MODEL,  # Use large model for 3072 dimensions
            input=text
        )
        embedding = response.data[0].embedding
        print(f"Successfully embedded text, vector length: {len(embedding)}", file=sys.stderr)
        
        # Check if dimensions match the expected dimensions for the Vector Search index
        if len(embedding) != EXPECTED_DIMENSIONS:
            print(f"WARNING: Embedding dimensions {len(embedding)} don't match expected dimensions {EXPECTED_DIMENSIONS}", file=sys.stderr)
            print(f"This may cause issues with Vector Search.", file=sys.stderr)
        
        return embedding
    except Exception as e:
        print(f"Error during embedding: {str(e)}", file=sys.stderr)
        print(traceback.format_exc(), file=sys.stderr)
        raise

# Retrieve chunk content from Firestore
def retrieve_chunk_content(chunk_id):
    """Retrieve the actual text content for a chunk ID from Firestore"""
    try:
        # Skip embedding-only documents
        if chunk_id.endswith('_embedding'):
            print(f"Skipping embedding document: {chunk_id}", file=sys.stderr)
            # Try to get the main document by removing the _embedding suffix
            main_chunk_id = chunk_id.replace('_embedding', '')
            return retrieve_chunk_content(main_chunk_id)
        
        doc_ref = db.collection('contract_chunks').document(chunk_id)
        doc = doc_ref.get()
        
        if doc.exists:
            data = doc.to_dict()
            content = data.get('text', '')
            metadata = data.get('metadata', {})
            
            # Extract relevant metadata to enhance the content
            page = metadata.get('page', '')
            heading = metadata.get('heading', '')
            article = metadata.get('article', '')
            
            # Format content with metadata
            if article:
                content = f"[{article}] {content}"
            elif heading:
                content = f"[{heading}] {content}"
            
            if page:
                content += f" (Page {page})"
            
            print(f"Retrieved content for {chunk_id}: {content[:100]}...", file=sys.stderr)
            return content
        else:
            print(f"Chunk {chunk_id} not found in Firestore", file=sys.stderr)
            
            # Check if there's an embedding document with this ID
            embedding_doc_ref = db.collection('contract_chunks').document(f"{chunk_id}_embedding")
            embedding_doc = embedding_doc_ref.get()
            
            if embedding_doc.exists:
                print(f"Found embedding document for {chunk_id}, trying to retrieve main document", file=sys.stderr)
                # Extract the chunk_id from the embedding document
                embedding_data = embedding_doc.to_dict()
                original_chunk_id = embedding_data.get('chunk_id')
                
                if original_chunk_id and original_chunk_id != chunk_id:
                    return retrieve_chunk_content(original_chunk_id)
            
            return f"[Content for {chunk_id} not found]"
            
    except Exception as e:
        print(f"Error retrieving chunk {chunk_id}: {e}", file=sys.stderr)
        return f"[Error retrieving {chunk_id}]"

# Answer generation from neighbors
def generate_answer(question, neighbors):
    print(f"Generating answer for question: {question}", file=sys.stderr)
    print(f"Number of neighbors: {len(neighbors)}", file=sys.stderr)
    
    try:
        context_parts = []
        for i, neighbor in enumerate(neighbors):
            try:
                datapoint_id = neighbor.get("datapoint", {}).get("datapointId", "")
                distance = neighbor.get("distance", "")
                
                # Retrieve the actual content from Firestore
                content = retrieve_chunk_content(datapoint_id)
                
                # Add to context with relevance score
                context_parts.append(f"[Relevance: {1-distance:.2f}] {content}")
                
                print(f"Retrieved content for {datapoint_id}: {content[:100]}...", file=sys.stderr)
            except Exception as e:
                print(f"Error processing neighbor {i}: {str(e)}", file=sys.stderr)
        
        context = "\n\n".join(context_parts)
        
        # Updated prompt to use HTML tables instead of Markdown tables
        prompt = f"""You are Union Buddy, a knowledgeable UAW-Stellantis contract assistant.

When answering questions, use a mix of Markdown and HTML formatting:

1. Use Markdown for headers (## Heading) and general text formatting
2. Use HTML for tables with this format:

For vacation entitlements and similar information, use HTML tables like this:

<h2>Vacation Time Entitlement</h2>
<table style="border-collapse: collapse; width: 100%; border: 1px solid #3a3a3c;">
  <thead>
    <tr>
      <th style="border: 1px solid #3a3a3c; padding: 8px; background-color: rgba(88, 101, 242, 0.2);">Years of Service</th>
      <th style="border: 1px solid #3a3a3c; padding: 8px; background-color: rgba(88, 101, 242, 0.2);">Hours</th>
      <th style="border: 1px solid #3a3a3c; padding: 8px; background-color: rgba(88, 101, 242, 0.2);">Days</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">0 but &lt; 1 year</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">40</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">5</td>
    </tr>
    <tr style="background-color: rgba(255, 255, 255, 0.05);">
      <td style="border: 1px solid #3a3a3c; padding: 8px;">1 but &lt; 3 years</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">40</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">5</td>
    </tr>
    <tr>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">3 but &lt; 5 years</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">60</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">7.5</td>
    </tr>
    <tr style="background-color: rgba(255, 255, 255, 0.05);">
      <td style="border: 1px solid #3a3a3c; padding: 8px;">5 but &lt; 10 years</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">80</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">10</td>
    </tr>
    <tr>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">10 but &lt; 15 years</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">100</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">12.5</td>
    </tr>
    <tr style="background-color: rgba(255, 255, 255, 0.05);">
      <td style="border: 1px solid #3a3a3c; padding: 8px;">15 but &lt; 20 years</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">120</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">15</td>
    </tr>
    <tr>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">20 or more years</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">160</td>
      <td style="border: 1px solid #3a3a3c; padding: 8px;">20</td>
    </tr>
  </tbody>
</table>

Always maintain a professional, friendly tone and end your response with a follow-up question.
If information is not in the contract, clearly state: "This information is not specified in the UAW-Stellantis contract."

Contract Context:
{context}

Question: {question}

Answer:"""
        
        response = openai.chat.completions.create(
            model="gpt-4",
            messages=[{"role": "user", "content": prompt}]
        )
        answer = response.choices[0].message.content
        print(f"Generated answer: {answer[:100]}...", file=sys.stderr)
        return answer
    except Exception as e:
        print(f"Error during answer generation: {str(e)}", file=sys.stderr)
        print(traceback.format_exc(), file=sys.stderr)
        raise

@app.route("/chat", methods=["POST"])
def chat():
    print(f"Received request: {request.method} {request.path}", file=sys.stderr)
    print(f"Request headers: {dict(request.headers)}", file=sys.stderr)
    print(f"Request data: {request.get_data()}", file=sys.stderr)
    
    try:
        user_query = request.json.get("query", "")
        if not user_query:
            print("Query not provided in request", file=sys.stderr)
            return jsonify({"error": "Query not provided"}), 400

        print(f"Processing query: {user_query}", file=sys.stderr)
        
        # Get embedding for user query
        user_vector = embed_text(user_query)
        print(f"Embedded query, vector length: {len(user_vector)}", file=sys.stderr)

        # Prepare the Vector Search request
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

        print(f"Sending request to Vector Search API: {VECTOR_SEARCH_ENDPOINT}", file=sys.stderr)
        
        response = requests.post(VECTOR_SEARCH_ENDPOINT, headers=headers, json=payload)
        print(f"Vector Search API response status: {response.status_code}", file=sys.stderr)
        print(f"Vector Search API response: {response.text[:500]}...", file=sys.stderr)
        
        if response.status_code != 200:
            return jsonify({"error": "Vertex AI query failed", "details": response.text}), 500

        response_data = response.json()
        neighbors = response_data.get("nearestNeighbors", [{}])[0].get("neighbors", [])
        print(f"Found {len(neighbors)} neighbors", file=sys.stderr)

        answer = generate_answer(user_query, neighbors)
        
        # Return only the answer, no debug info
        return jsonify({"answer": answer})
        
    except Exception as e:
        print(f"Error in chat endpoint: {str(e)}", file=sys.stderr)
        print(traceback.format_exc(), file=sys.stderr)
        return jsonify({"error": str(e)}), 500

@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint"""
    return jsonify({"status": "healthy", "service": "chatbot-backend"})

if __name__ == "__main__":
    app.run(debug=False, port=8080, host="0.0.0.0")
