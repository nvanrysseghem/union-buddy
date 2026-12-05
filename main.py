import os
import sys
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import Flask, request, jsonify, send_from_directory
import openai
from google.cloud import firestore
from google.cloud.firestore_v1.vector import Vector
from google.cloud.firestore_v1.base_vector_query import DistanceMeasure

# The static site is served from this same container, so the browser calls
# /chat on its own origin and no load balancer or CORS policy is needed.
STATIC_DIR = "unionbuddy.app"

app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="")

PROJECT_ID = os.environ.get("PROJECT_ID")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
COLLECTION = os.environ.get("CHUNK_COLLECTION", "chunks")
ANSWER_MODEL = os.environ.get("ANSWER_MODEL", "gpt-5-mini")
NEIGHBORS = int(os.environ.get("NEIGHBOR_COUNT", "5"))
# The plants this serves are on Eastern time; "today" should mean their today.
PLANT_TZ = ZoneInfo(os.environ.get("PLANT_TIMEZONE", "America/Detroit"))

if not OPENAI_API_KEY:
    raise EnvironmentError("Missing required environment variable: OPENAI_API_KEY")

openai.api_key = OPENAI_API_KEY
db = firestore.Client()


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def embedding_model():
    """
    The model that embedded the chunks, read from Firestore rather than
    hardcoded. Index and query MUST use the same model: a mismatch returns
    plausible-looking nonsense with no error, so this is read from the
    source of truth and cached for the life of the process.
    """
    if not hasattr(embedding_model, "_cached"):
        snap = db.document("_meta/embedding").get()
        if not snap.exists:
            raise RuntimeError(
                "No _meta/embedding document in Firestore. Run "
                "embed_to_firestore.py load before starting the service."
            )
        embedding_model._cached = snap.to_dict()["model"]
        log(f"Embedding model (from _meta): {embedding_model._cached}")
    return embedding_model._cached


def embed(text):
    r = openai.embeddings.create(model=embedding_model(), input=text)
    return r.data[0].embedding


def retrieve(question, k=NEIGHBORS):
    """Nearest chunks from Firestore's native vector search."""
    hits = db.collection(COLLECTION).find_nearest(
        vector_field="embedding",
        query_vector=Vector(embed(question)),
        distance_measure=DistanceMeasure.COSINE,
        limit=k,
    ).get()
    return [h.to_dict() for h in hits]


PROMPT = """You are Union Buddy, an assistant that answers questions about \
the UAW-Stellantis national hourly agreement.

Rules you must follow:

1. Today is {today}. The contract lists dated items -- holidays, wage increases, contract years -- by explicit date. When the question says "this year", "next", "upcoming", "so far" or similar, work out what that means from today's date and answer about those dates. Say which dates you used. If today falls outside every period the excerpts cover, say so rather than guessing.
2. Answer ONLY from the contract excerpts below. They are the whole of what \
you know. Do not use outside knowledge about union contracts, and do not \
infer terms that are not stated.
3. Cite the section for every claim, using the citation given with the \
excerpt, for example "(Section 81, Bereavement Pay, p. 90)".
4. If the excerpts do not answer the question, say so plainly: "I couldn't \
find that in the contract excerpts I have. Check with your committeeperson." \
Do not guess, and do not fill the gap with what is typical.
5. Never state a number, date, deadline, or dollar amount that does not \
appear in the excerpts.
6. Use short paragraphs or a Markdown table. Keep it plain and direct.
7. End every answer with exactly this line:

_Unofficial — verify with your committeeperson or the contract itself._

Contract excerpts:
{context}

Question: {question}
"""


def build_context(chunks):
    parts = []
    for c in chunks:
        citation = c.get("citation") or c.get("source") or "unknown section"
        page = f", p. {c['page']}" if c.get("page") else ""
        parts.append(f"[{citation}{page}]\n{c.get('text', '')}")
    return "\n\n".join(parts)


def generate_answer(question, chunks):
    response = openai.chat.completions.create(
        model=ANSWER_MODEL,
        messages=[{
            "role": "user",
            "content": PROMPT.format(
                today=datetime.now(PLANT_TZ).strftime("%A, %d %B %Y"),
                context=build_context(chunks),
                question=question),
        }],
    )
    return response.choices[0].message.content


@app.route("/chat", methods=["POST"])
def chat():
    try:
        payload = request.get_json(silent=True) or {}
        user_query = (payload.get("query") or "").strip()
        if not user_query:
            return jsonify({"error": "Query not provided"}), 400

        chunks = retrieve(user_query)
        log(f"Query: {user_query[:80]} -> {len(chunks)} chunks")

        if not chunks:
            return jsonify({
                "answer": "I couldn't find anything in the contract for that. "
                          "Check with your committeeperson.\n\n"
                          "_Unofficial — verify with your committeeperson or "
                          "the contract itself._",
                "citations": [],
            })

        return jsonify({
            "answer": generate_answer(user_query, chunks),
            "citations": [
                {"citation": c.get("citation"), "page": c.get("page")}
                for c in chunks
            ],
        })

    except Exception as e:
        log(f"Error in /chat: {e}\n{traceback.format_exc()}")
        return jsonify({"error": "Something went wrong handling that question."}), 500


@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy", "service": "union-buddy"})


if __name__ == "__main__":
    app.run(debug=False, port=int(os.environ.get("PORT", 8080)), host="0.0.0.0")
